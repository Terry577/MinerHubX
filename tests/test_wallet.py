"""Offline wallet boundary tests. Oyster RPC is simulated; no coins or network used."""
import hashlib
import errno
import importlib.util
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from decimal import Decimal
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
import webauthn
from wallet_service import WalletManager, WalletError, b64, unb64, money, default_key_file, FeeEstimates, sync_status


class FakeWallet(WalletManager):
    def __init__(self, *args):
        super().__init__(*args)
        self.sent = []
        self.txs = []
        self.uncertain = False
        self.locked = True
        self.balance = Decimal("10.00000000")
        self.confirmations = {}

    def _start(self, cfg):
        pass

    def _initialize(self, cfg):
        cfg.update(state="ready", address="prl1ptestreceiveaddress000000000000000000000000")
        self.save(cfg)
        return {"status": "complete"}

    def _rpc(self, cfg, method, params=(), timeout=12):
        if method == "walletpassphrase":
            self.locked = False
        elif method == "walletlock":
            self.locked = True
        elif method == "walletislocked":
            return self.locked
        elif method == "getsyncprogress":
            return {"synced": True, "header_height": 100, "filter_header_height": 100, "block_height": 100, "best_peer_height": 100, "connections": 3}
        elif method == "getbalance":
            return str(self.balance)
        elif method == "gettransaction":
            if params[0] not in self.confirmations:
                raise WalletError("transaction not found")
            return {"confirmations": self.confirmations[params[0]]}
        elif method == "validateaddress":
            return {"isvalid": True}
        elif method == "listtransactions":
            return self.txs
        elif method == "sendtoaddress":
            assert not self.locked
            self.sent.append(params)
            txid = format(len(self.sent), "064x")
            self.balance -= Decimal(params[1]) + Decimal(params[2]) / 4
            self.confirmations[txid] = 0
            if self.uncertain:
                raise WalletError("simulated lost response")
            return txid
        elif method == "getnewaddress":
            return "prl1ptestnewaddress000000000000000000000000000"


class WalletTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        binary = root / "oyster-test-placeholder"
        binary.touch()  # It is never executed by FakeWallet.
        self.wallet = FakeWallet(root / "wallet-data", root / "wallet.key", binary)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.wallet.close)
        self.context = {"origin": "https://miner.example.com", "rp_id": "miner.example.com", "ip": "127.0.0.1", "session": "session", "generation": "generation"}
        self.keys = {}
        self.private = {}
        self.counters = {}
        self.key1 = self.new_key("wallet-device")

    def new_key(self, name):
        private = ec.generate_private_key(ec.SECP256R1())
        public = private.public_key().public_numbers()
        cid = b64(secrets.token_bytes(32))
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: public.x.to_bytes(32, "big"), -3: public.y.to_bytes(32, "big")})
        self.keys[cid] = {"name": name, "rp_id": self.context["rp_id"], "public_key": b64(cose), "sign_count": 0, "user_id": b64(secrets.token_bytes(32))}
        self.private[cid] = private
        self.counters[cid] = 0
        return cid

    def assertion(self, record, cid=None, origin=None, uv=True):
        cid = cid or self.key1
        self.counters[cid] += 1
        client = json.dumps({"type": "webauthn.get", "challenge": record["challenge"], "origin": origin or self.context["origin"], "crossOrigin": False}, separators=(",", ":")).encode()
        auth = hashlib.sha256(self.context["rp_id"].encode()).digest() + bytes([5 if uv else 1]) + self.counters[cid].to_bytes(4, "big")
        signature = self.private[cid].sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": cid, "rawId": cid, "type": "public-key", "response": {"clientDataJSON": b64(client), "authenticatorData": b64(auth), "signature": b64(signature), "userHandle": self.keys[cid]["user_id"]}}

    def verifier(self, credential, challenge, key):
        try:
            result = webauthn.verify_authentication_response(credential=credential, expected_challenge=unb64(challenge),
                expected_origin=self.context["origin"], expected_rp_id=self.context["rp_id"], credential_public_key=unb64(key["public_key"]),
                credential_current_sign_count=key["sign_count"], require_user_verification=True)
            return result.new_sign_count
        except Exception:
            raise WalletError("assertion rejected") from None

    def prepare(self, action, **body):
        return self.wallet.prepare(action, body, self.context, self.keys)

    def complete(self, ident, record, cid=None):
        return self.wallet.confirm(ident, self.assertion(record, cid), self.context, self.verifier, lambda: True)

    def create(self):
        ident, record = self.prepare("create", network="mainnet")
        self.complete(ident, record)

    def send(self):
        return self.prepare("send", address="prl1ptestdestination00000000000000000000000000", amount="1.00000001", fee_rate="0.00001000")

    def auto_rule(self, threshold="2.00000000", enabled=True, address="prl1ptestautodestination0000000000000000000000", level="medium"):
        if self.wallet.config() is None:
            self.create()
        self.wallet.fee_estimates._fetch = lambda base, blocks: "0.01000000"
        return self.prepare("auto_config", enabled=enabled, threshold=threshold, address=address, fee_level=level)

    def enable_auto(self, **values):
        ident, record = self.auto_rule(**values)
        self.complete(ident, record)

    def auto_tick(self, advance=0):
        self.auto_now = getattr(self, "auto_now", int(time.time())) + advance
        with patch("wallet_service.time.time", side_effect=lambda: self.auto_now):
            return self.wallet.auto_tick()

    def test_auto_rule_is_passkey_authorized_and_frozen_until_verified(self):
        ident, record = self.auto_rule()
        self.assertNotIn("auto", self.wallet.config())
        self.assertEqual(record["summary"]["max_fee_rate"], "0.03000000")
        login_only = self.new_key("login-only")
        with self.assertRaises(WalletError):
            self.complete(ident, record, login_only)
        ident, record = self.auto_rule()
        record["secret"]["policy"]["address"] = "attacker-ignored"
        record["secret"]["policy"]["threshold"] = "9.00000000"
        self.complete(ident, record)
        saved = self.wallet.config()["auto"]
        self.assertEqual(saved["threshold"], "2.00000000")
        self.assertNotEqual(saved["address"], "attacker-ignored")
        self.assertEqual(saved["authorized_by"], self.key1)
        ident, record = self.auto_rule(address="prl1ptestchangedaddress0000000000000000000000")
        self.assertEqual(self.wallet.config()["auto"]["address"], saved["address"])
        self.complete(ident, record)
        self.assertNotEqual(self.wallet.config()["auto"]["address"], saved["address"])

    def test_auto_sends_exact_threshold_waits_confirmation_and_obeys_cooldown(self):
        self.enable_auto(threshold="2.00000001")
        first = self.auto_tick()
        self.assertEqual(first["status"], "sent")
        self.assertTrue(self.wallet.locked)
        self.assertEqual(str(self.wallet.sent[0][1]), "2.00000001")
        self.auto_tick()  # Every scheduler invocation within the minute is a no-op.
        self.assertEqual(len(self.wallet.sent), 1)
        self.auto_tick(61)
        self.assertEqual(self.wallet._auto_runtime()["state"], "waiting_confirmation")
        self.assertEqual(len(self.wallet.sent), 1)
        self.wallet.confirmations[first["txid"]] = 1
        second = self.auto_tick(61)
        self.assertEqual(second["status"], "sent")
        self.assertEqual(len(self.wallet.sent), 2)
        self.assertTrue(all(item[1] == Decimal("2.00000001") for item in self.wallet.sent))
        self.assertTrue(all(row["source"] == "auto" for row in self.wallet.status()["outgoing"]))

    def test_auto_threshold_and_fee_reserve_boundaries(self):
        self.enable_auto()
        for balance, state in (("1.99999999", "waiting_balance"), ("2.00000000", "waiting_fee"), ("2.00999999", "waiting_fee")):
            self.wallet.balance = Decimal(balance)
            self.auto_tick(61)
            self.assertEqual(self.wallet._auto_runtime()["state"], state)
            self.assertEqual(self.wallet.sent, [])
        self.wallet.balance = Decimal("2.01000000")
        self.assertEqual(self.auto_tick(61)["status"], "sent")
        self.assertEqual(self.wallet.sent[0][1], Decimal("2.00000000"))

    def test_auto_disabled_and_pending_old_policy_cannot_reenable_it(self):
        ident, record = self.auto_rule()
        self.wallet.disable_auto()
        with self.assertRaisesRegex(WalletError, "规则已更新或关闭"):
            self.complete(ident, record)
        self.auto_tick(61)
        self.assertFalse(self.wallet.sent)
        self.enable_auto()
        self.wallet.disable_auto()
        self.auto_tick(61)
        self.assertFalse(self.wallet.sent)

    def test_auto_pauses_on_stale_or_excessive_fees_and_offline_sync(self):
        self.enable_auto()
        with patch.object(self.wallet.fee_estimates, "get", return_value={"available":True,"stale":True,"network":"mainnet","levels":[]}):
            self.auto_tick()
        self.assertEqual(self.wallet.sent, [])
        with patch.object(self.wallet.fee_estimates, "get", return_value={"available":True,"stale":False,"network":"mainnet","levels":[{"id":"medium","label":"标准","fee_rate":"0.03000001"}]}):
            self.auto_tick(61)
        self.assertIn("费率超过", self.wallet._auto_runtime()["message"])
        rpc = self.wallet._rpc
        def offline(cfg, method, params=(), timeout=12):
            return {"synced":True,"connections":0} if method == "getsyncprogress" else rpc(cfg,method,params,timeout)
        with patch.object(self.wallet, "_rpc", side_effect=offline):
            self.auto_tick(61)
        self.assertFalse(self.wallet.sent)

    def test_auto_uncertain_send_is_never_resent_and_reconciles_without_page(self):
        self.enable_auto()
        self.wallet.uncertain = True
        self.assertEqual(self.auto_tick()["status"], "unknown")
        self.wallet.uncertain = False
        self.auto_tick(61)
        self.assertEqual(self.wallet._auto_runtime()["state"], "blocked")
        self.assertEqual(len(self.wallet.sent), 1)
        txid = next(iter(self.wallet.confirmations))
        self.wallet.txs = [{"category":"send","address":self.wallet.sent[0][0],"amount":"-2.00000000","time":self.auto_now,"txid":txid}]
        self.auto_tick(61)
        self.assertEqual(self.wallet._auto_runtime()["state"], "waiting_confirmation")
        self.assertEqual(len(self.wallet.sent), 1)

    def test_auto_policy_and_unknown_transfer_survive_restart(self):
        self.enable_auto()
        self.wallet.uncertain = True
        self.auto_tick()
        self.wallet.close()
        root = Path(self.temp.name)
        self.wallet = FakeWallet(root / "wallet-data", root / "wallet.key", root / "oyster-test-placeholder")
        self.wallet.fee_estimates._fetch = lambda base, blocks: "0.01000000"
        self.addCleanup(self.wallet.close)
        self.assertTrue(self.wallet.config()["auto"]["enabled"])
        self.auto_tick(61)
        self.assertEqual(self.wallet._auto_runtime()["state"], "blocked")
        self.assertEqual(self.wallet.sent, [])

    def test_auto_recovery_and_authority_revocation_disable_rule(self):
        self.enable_auto()
        new = self.new_key("second-wallet-key")
        ident, record = self.prepare("trust_add", credential_id=new)
        self.complete(ident, record)
        ident, record = self.prepare("trust_remove", credential_id=self.key1)
        self.complete(ident, record, new)
        self.assertFalse(self.wallet.config()["auto"]["enabled"])
        ident, record = self.auto_rule()
        self.complete(ident, record, new)
        ident, record = self.prepare("recover", mnemonic=self.wallet.config()["mnemonic"])
        self.complete(ident, record, new)
        self.assertFalse(self.wallet.config()["auto"]["enabled"])
        self.auto_tick(61)
        self.assertFalse(self.wallet.sent)

    def test_auto_config_validates_address_network_and_threshold(self):
        self.create()
        for threshold in ("0", "NaN", "0.000000001"):
            with self.assertRaises(WalletError):
                self.auto_rule(threshold=threshold)
        with self.assertRaisesRegex(WalletError, "不能转回本钱包"):
            self.auto_rule(address=self.wallet.config()["address"])
        rpc = self.wallet._rpc
        def invalid(cfg,method,params=(),timeout=12):
            return {"isvalid":False} if method == "validateaddress" else rpc(cfg,method,params,timeout)
        with patch.object(self.wallet, "_rpc", side_effect=invalid):
            with self.assertRaisesRegex(WalletError, "地址无效"):
                self.auto_rule()

    def test_auto_disable_during_price_lookup_cancels_execution_and_preparation(self):
        self.enable_auto()
        entered, release = threading.Event(), threading.Event()
        quotes = self.wallet.fees()
        def waiting(network):
            entered.set()
            self.assertTrue(release.wait(3))
            return quotes
        with patch.object(self.wallet.fee_estimates, "get", side_effect=waiting):
            runner = threading.Thread(target=self.wallet.auto_tick)
            runner.start()
            self.assertTrue(entered.wait(3))
            self.wallet.disable_auto()
            release.set(); runner.join(3)
            self.assertFalse(runner.is_alive())
        self.assertFalse(self.wallet.sent)
        entered.clear(); release.clear()
        errors = []
        def prepare_old():
            try:
                self.auto_rule()
            except WalletError as error:
                errors.append(str(error))
        with patch.object(self.wallet.fee_estimates, "get", side_effect=waiting):
            preparer = threading.Thread(target=prepare_old)
            preparer.start()
            self.assertTrue(entered.wait(3))
            self.wallet.disable_auto()
            release.set(); preparer.join(3)
        self.assertTrue(errors)
        self.assertIn("规则已更新或关闭", errors[0])

    def test_auto_concurrent_scheduler_ticks_submit_only_once(self):
        self.enable_auto()
        barrier = threading.Barrier(3)
        def run():
            barrier.wait()
            self.wallet.auto_tick()
        runners = [threading.Thread(target=run) for _ in range(2)]
        for runner in runners:
            runner.start()
        barrier.wait()
        for runner in runners:
            runner.join(3)
            self.assertFalse(runner.is_alive())
        self.assertEqual(len(self.wallet.sent), 1)

    def test_auto_upgrade_preserves_existing_wallet_and_manual_journal(self):
        self.create()
        ident, record = self.send()
        self.complete(ident, record)
        phrase = self.wallet.config()["mnemonic"]
        self.wallet.db.execute("ALTER TABLE intents DROP COLUMN source")
        self.wallet.db.execute("DROP TABLE auto_runtime")
        self.wallet.close()
        root = Path(self.temp.name)
        self.wallet = FakeWallet(root / "wallet-data", root / "wallet.key", root / "oyster-test-placeholder")
        self.addCleanup(self.wallet.close)
        self.assertEqual(self.wallet.config()["mnemonic"], phrase)
        row = self.wallet.db.execute("SELECT source,status FROM intents WHERE id=?", (ident,)).fetchone()
        self.assertEqual(row["source"], "manual")
        self.assertEqual(row["status"], "sent")
        self.assertFalse(self.wallet.status()["auto"]["enabled"])

    def test_auto_blocks_after_unexpected_manual_broadcast_journal_failure(self):
        self.enable_auto()
        ident, record = self.send()
        def interrupted(ident, action, cfg, record):
            summary = record["summary"]
            with self.wallet._unlocked(cfg):
                self.wallet._rpc(cfg,"sendtoaddress",[summary["address"],Decimal(summary["amount"]),Decimal(summary["fee_rate"])])
            raise RuntimeError("simulated interruption before journal update")
        with patch.object(self.wallet, "_perform", side_effect=interrupted):
            with self.assertRaises(RuntimeError):
                self.complete(ident, record)
        self.assertEqual(self.wallet.db.execute("SELECT status FROM intents WHERE id=?", (ident,)).fetchone()[0], "unknown")
        self.auto_tick()
        self.assertEqual(len(self.wallet.sent), 1)
        self.assertEqual(self.wallet._auto_runtime()["state"], "blocked")

    def test_decimal_inputs_are_exact_and_invalid_values_are_rejected(self):
        self.assertEqual(money("0.00000001"), "0.00000001")
        self.assertEqual(money("1.1"), "1.10000000")
        for value in (1.1, "NaN", "Infinity", "1e-8", "-1", "0", "0.000000001", "01", ""):
            with self.subTest(value=value), self.assertRaises(WalletError):
                money(value)

    def test_default_key_location_preserves_existing_legacy_key(self):
        root = Path(self.temp.name) / "deployment"
        root.mkdir()
        self.assertEqual(default_key_file(root), root / "wallet-secrets" / "wallet.key")
        legacy = root / "wallet.key"
        original = secrets.token_bytes(32)
        legacy.write_bytes(original)
        self.assertEqual(default_key_file(root), legacy)
        self.assertEqual(legacy.read_bytes(), original)
        self.assertFalse((root / "wallet-secrets").exists())
        legacy.unlink()
        legacy.symlink_to(root / "missing-key")
        # A broken legacy link must fail closed, not select a new master key.
        self.assertEqual(default_key_file(root), legacy)

    def test_failed_database_initialization_releases_directory_lock(self):
        import sqlite3
        root = Path(self.temp.name) / "retry"
        args = (root / "wallet-data", root / "wallet-secrets" / "wallet.key", root / "oyster")
        with patch("wallet_service.sqlite3.connect", side_effect=sqlite3.OperationalError("read only")):
            with self.assertRaises(sqlite3.OperationalError):
                WalletManager(*args)
        retry = WalletManager(*args)
        try:
            self.assertFalse(retry.status()["configured"])
        finally:
            retry.close()

    def test_read_only_storage_returns_actionable_http_error_and_can_retry(self):
        source = Path(__file__).resolve().parents[1] / "server" / "server.py"
        spec = importlib.util.spec_from_file_location("wallet_storage_server", source)
        server = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"MINERHUB_DATA": str(Path(self.temp.name) / "storage-panel" / "data")}):
            spec.loader.exec_module(server)
        server.init_db(quiet=True)
        server.sset("public_url", self.context["origin"])
        token = server.make_session()
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        req = urllib.request.Request("http://127.0.0.1:%d/api/wallet/status" % httpd.server_port,
                                     headers={"Cookie": "mh_session=" + token})
        try:
            with patch("wallet_service.WalletManager", side_effect=OSError(errno.EROFS, "Read-only file system", "/private-detail")):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(req)
                self.assertEqual(error.exception.code, 400)
                data = json.load(error.exception)
                self.assertIn("install-server.sh", data["error"])
                self.assertNotIn("private-detail", data["error"])
            # A failed attempt does not retain a broken manager or lock.
            with urllib.request.urlopen(req) as response:
                data = json.load(response)
            self.assertTrue(data["ok"])
            self.assertFalse(data["configured"])
            self.assertEqual(server.WALLET_MANAGER.key_file.parent.name, "wallet-secrets")
        finally:
            httpd.shutdown(); httpd.server_close(); thread.join()
            if server.WALLET_MANAGER:
                server.WALLET_MANAGER.close()
            server.DB.close()

    def test_seed_is_encrypted_before_creation_and_never_in_status(self):
        ident, record = self.prepare("create", network="mainnet")
        phrase = record["secret"]["mnemonic"]
        for file in (Path(self.temp.name) / "wallet-data").glob("wallet.sqlite3*"):
            self.assertNotIn(phrase.encode(), file.read_bytes())
        self.complete(ident, record)
        self.assertNotIn("mnemonic", json.dumps(self.wallet.status()))
        self.assertEqual((Path(self.temp.name) / "wallet.key").stat().st_mode & 0o777, 0o600)

    def test_wrong_key_fails_closed_without_overwriting_wallet(self):
        self.create()
        path = Path(self.temp.name) / "wallet.key"
        path.write_bytes(secrets.token_bytes(32))
        with self.assertRaises(WalletError):
            self.wallet.config()
        with self.assertRaises(WalletError):
            self.prepare("create")

    def test_login_passkey_does_not_automatically_get_wallet_authority(self):
        self.create()
        new = self.new_key("new-login-only")
        ident, record = self.prepare("seed")
        self.assertNotIn(new, record["keys"])
        with self.assertRaises(WalletError):
            self.complete(ident, record, new)
        with self.assertRaises(WalletError):
            self.complete(ident, record)

    def test_trust_changes_require_an_existing_wallet_key(self):
        self.create()
        new = self.new_key("second-device")
        ident, record = self.prepare("trust_add", credential_id=new)
        self.complete(ident, record)
        ident, record = self.prepare("seed")
        self.assertIn(new, record["keys"])
        result = self.complete(ident, record, new)
        self.assertTrue(self.wallet.mnemonic.check(result["mnemonic"]))

    def test_signature_origin_uv_and_replay_are_enforced(self):
        self.create()
        for options in ({"origin": "https://evil.example"}, {"uv": False}):
            ident, record = self.send()
            with self.assertRaises(WalletError):
                self.wallet.confirm(ident, self.assertion(record, **options), self.context, self.verifier, lambda: True)
            with self.assertRaises(WalletError):
                self.complete(ident, record)
        self.assertEqual(self.wallet.sent, [])

    def test_transfer_is_single_use_and_keeps_exact_prepared_amount(self):
        self.create()
        ident, record = self.send()
        result = self.complete(ident, record)
        self.assertEqual(result["status"], "sent")
        self.assertEqual(str(self.wallet.sent[0][1]), "1.00000001")
        self.assertTrue(self.wallet.locked)
        with self.assertRaises(WalletError):
            self.complete(ident, record)
        self.assertEqual(len(self.wallet.sent), 1)

    def test_timeout_blocks_new_transfers_and_reconciles_without_resending(self):
        self.create()
        self.wallet.uncertain = True
        ident, record = self.send()
        result = self.complete(ident, record)
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(self.wallet.locked)
        with self.assertRaises(WalletError):
            self.send()
        self.assertTrue(self.wallet.status()["blocked"])
        self.wallet.txs = [{"category": "send", "address": record["summary"]["address"], "amount": "-1.00000001", "time": int(__import__('time').time()), "txid": "b"*64, "confirmations": 0}]
        self.assertFalse(self.wallet.status()["blocked"])
        self.assertEqual(len(self.wallet.sent), 1)

    def test_recovery_requires_seed_and_replaces_only_authority(self):
        self.create()
        before = self.wallet.config()
        new = self.new_key("recovered-device")
        with self.assertRaises(WalletError):
            self.prepare("recover", mnemonic=self.wallet.mnemonic.generate())
        ident, record = self.prepare("recover", mnemonic=before["mnemonic"])
        self.complete(ident, record, new)
        after = self.wallet.config()
        self.assertEqual(after["wallet_id"], before["wallet_id"])
        self.assertEqual(after["mnemonic"], before["mnemonic"])
        self.assertEqual(set(after["trusted"]), {new})

    def test_expiration_and_revoked_session_cannot_authorize(self):
        self.create()
        ident, record = self.send()
        self.wallet.db.execute("UPDATE intents SET expires=0 WHERE id=?", (ident,))
        with self.assertRaises(WalletError):
            self.complete(ident, record)
        ident, record = self.send()
        with self.assertRaises(WalletError):
            self.wallet.confirm(ident, self.assertion(record), self.context, self.verifier, lambda: False)
        self.assertFalse(self.wallet.sent)

    def test_interrupted_send_stays_blocked_across_restart(self):
        self.create()
        ident, record = self.send()
        self.wallet.db.execute("UPDATE intents SET status='executing' WHERE id=?", (ident,))
        self.wallet.close()
        root = Path(self.temp.name)
        self.wallet = FakeWallet(root / "wallet-data", root / "wallet.key", root / "oyster-test-placeholder")
        self.addCleanup(self.wallet.close)
        self.assertTrue(self.wallet.status()["blocked"])
        with self.assertRaises(WalletError):
            self.send()
        self.assertEqual(self.wallet.sent, [])

    def test_last_wallet_authority_cannot_be_removed(self):
        self.create()
        with self.assertRaises(WalletError):
            self.prepare("trust_remove", credential_id=self.key1)

    def test_transfer_blocks_disconnected_wallet_even_if_last_sync_completed(self):
        self.create()
        rpc = self.wallet._rpc
        def disconnected(cfg, method, params=(), timeout=12):
            return {"synced": True, "connections": 0} if method == "getsyncprogress" else rpc(cfg, method, params, timeout)
        with patch.object(self.wallet, "_rpc", side_effect=disconnected):
            with self.assertRaisesRegex(WalletError, "网络节点"):
                self.send()
        self.assertFalse(self.wallet.sent)

    def test_http_api_cannot_change_destination_after_passkey_authorization(self):
        source = Path(__file__).resolve().parents[1] / "server" / "server.py"
        spec = importlib.util.spec_from_file_location("wallet_test_server", source)
        server = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"MINERHUB_DATA": str(Path(self.temp.name) / "panel")}):
            spec.loader.exec_module(server)
        server.init_db(quiet=True)
        server.sset("public_url", self.context["origin"])
        server.WALLET_MANAGER = self.wallet
        key = self.keys[self.key1]
        server.sset("passkey_user_id", key["user_id"])
        server.x("INSERT INTO passkeys VALUES(?,?,?,?,?,?,?)", (self.key1,key["rp_id"],unb64(key["public_key"]),0,key["name"],0,0))
        token = server.make_session()
        self.create()
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        def request(op, body=None, cookie=True):
            headers={"Content-Type":"application/json","X-MinerHubX-Request":"1","Origin":self.context["origin"]}
            if cookie:
                headers["Cookie"]="mh_session="+token
            path=op if op.startswith("/") else "/api/wallet/"+op
            req=urllib.request.Request("http://127.0.0.1:%d%s" % (httpd.server_port,path), data=json.dumps(body).encode() if body is not None else None, headers=headers)
            with urllib.request.urlopen(req) as response:
                return json.load(response)
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:
                request("status", cookie=False)
            self.assertEqual(error.exception.code, 401)
            with self.assertRaises(urllib.error.HTTPError) as error:
                request("fees", cookie=False)
            self.assertEqual(error.exception.code, 401)
            with self.assertRaises(urllib.error.HTTPError) as error:
                request("auto/disable", {}, cookie=False)
            self.assertEqual(error.exception.code, 401)
            with patch.object(self.wallet.fee_estimates, "_fetch", return_value="0.02928028"):
                quotes = request("fees")
            self.assertTrue(quotes["ok"])
            self.assertEqual(len(quotes["levels"]), 3)
            self.assertNotIn("mnemonic", json.dumps(quotes))
            self.assertEqual(request("status")["sync_status"]["stage"], "synced")
            with self.assertRaises(urllib.error.HTTPError) as error:
                request("/api/passkey/delete", {"id":self.key1,"current_password":"does-not-grant-wallet-authority"})
            self.assertEqual(error.exception.code, 400)
            data=request("prepare", {"action":"send","address":"prl1ptestdestination00000000000000000000000000","amount":"1.00000001","fee_rate":"0.02928028","fee_level":"medium"})
            self.assertEqual(data["summary"]["fee_option"], "标准")
            credential=self.assertion({"challenge":data["options"]["challenge"]})
            result=request("confirm", {"intent_id":data["intent_id"],"credential":credential,"address":"attacker-ignored","amount":"9"})
            self.assertEqual(result["status"], "sent")
            self.assertEqual(str(self.wallet.sent[0][1]), "1.00000001")
            self.assertEqual(str(self.wallet.sent[0][2]), "0.02928028")
            self.assertNotEqual(self.wallet.sent[0][0], "attacker-ignored")
            data = request("prepare", {"action":"auto_config","enabled":True,"threshold":"2.00000000","address":"prl1ptestautodestination0000000000000000000000","fee_level":"medium"})
            credential = self.assertion({"challenge":data["options"]["challenge"]})
            request("confirm", {"intent_id":data["intent_id"],"credential":credential,"address":"attacker-ignored","threshold":"9","enabled":False})
            rule = self.wallet.config()["auto"]
            self.assertTrue(rule["enabled"])
            self.assertEqual(rule["threshold"], "2.00000000")
            self.assertNotEqual(rule["address"], "attacker-ignored")
            # An authenticated emergency stop needs no fresh Passkey assertion.
            self.assertFalse(request("auto/disable", {})["auto"]["enabled"])
        finally:
            httpd.shutdown(); httpd.server_close(); thread.join(); server.DB.close()


class WalletDisplayTests(unittest.TestCase):
    def test_sync_phases_use_known_network_height_and_never_invent_progress(self):
        progress = {"connections": 0, "header_height": 0, "filter_header_height": 0, "block_height": 0, "best_peer_height": 0, "synced": False}
        status = sync_status(progress)
        self.assertEqual(status["stage"], "connecting")
        self.assertIsNone(status["percent"])
        self.assertIsNone(status["target"])
        progress["connections"] = 3
        self.assertEqual(sync_status(progress)["stage"], "discovering")
        progress.update(best_peer_height=1000, header_height=250)
        self.assertEqual(sync_status(progress)["percent"], 25)
        self.assertEqual(sync_status(progress)["stage"], "headers")
        progress.update(header_height=1000, filter_header_height=400)
        self.assertEqual(sync_status(progress)["stage"], "filters")
        self.assertEqual(sync_status(progress)["percent"], 40)
        progress.update(filter_header_height=1000, block_height=800)
        self.assertEqual(sync_status(progress)["stage"], "wallet")
        self.assertEqual(sync_status(progress)["percent"], 80)
        self.assertIn("2 分钟", sync_status(progress, 130)["detail"])
        progress.update(block_height=1000)
        self.assertEqual(sync_status(progress)["stage"], "finalizing")
        self.assertIsNone(sync_status(progress)["percent"])
        progress["synced"] = True
        self.assertEqual(sync_status(progress)["percent"], 100)
        progress["connections"] = 0
        self.assertEqual(sync_status(progress)["stage"], "connecting")

    def test_fee_quotes_are_network_specific_cached_and_never_silently_substituted(self):
        estimator = FeeEstimates()
        now = 1000
        with patch("wallet_service.time.time", side_effect=lambda: now):
            with patch.object(estimator, "_fetch", side_effect=lambda base, target: {1:"0.03000000",10:"0.02000000",25:"0.01000000"}[target]) as fetch:
                result = estimator.get("mainnet")
                self.assertEqual([item["fee_rate"] for item in result["levels"]], ["0.03000000","0.02000000","0.01000000"])
                self.assertEqual([item["blocks"] for item in result["levels"]], [1,10,25])
                self.assertTrue(all(call.args[0].startswith("https://blockbook.pearlresearch.ai") for call in fetch.call_args_list))
                result["levels"][0]["fee_rate"]="tampered"
                self.assertEqual(estimator.get("mainnet")["levels"][0]["fee_rate"], "0.03000000")
                self.assertEqual(fetch.call_count, 3)
            now += 61
            with patch.object(estimator, "_fetch", side_effect=TimeoutError):
                stale = estimator.get("mainnet")
                self.assertTrue(stale["stale"])
                self.assertEqual(stale["updated"], 1000)
                self.assertEqual(stale["levels"][0]["fee_rate"], "0.03000000")
                missing = estimator.get("testnet")
                self.assertFalse(missing["available"])
                self.assertEqual(missing["levels"], [])
            with patch.object(estimator, "_fetch") as fetch:
                self.assertFalse(estimator.get("regtest")["available"])
                fetch.assert_not_called()

    def test_fee_quotes_reject_invalid_upstream_rates(self):
        import io
        opener = MagicMock()
        estimator = FeeEstimates()
        with patch("wallet_service.urllib.request.build_opener", return_value=opener):
            for value in ("-1", "0", "NaN", "Infinity", "10000000000", "0.123456789"):
                opener.open.return_value = io.BytesIO(json.dumps({"result": value}).encode())
                with self.subTest(value=value), self.assertRaises((ValueError, WalletError)):
                    estimator._fetch("https://blockbook.pearlresearch.ai", 1)
            opener.open.return_value = io.BytesIO(b'{"result":"0.02928028"}')
            self.assertEqual(estimator._fetch("https://blockbook.pearlresearch.ai", 1), "0.02928028")


if __name__ == "__main__":
    unittest.main()
