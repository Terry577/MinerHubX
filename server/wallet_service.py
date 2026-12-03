"""Managed Oyster hot wallet. No generic RPC endpoint and no signing code here."""
import base64
import contextlib
import fcntl
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from decimal import Decimal

NOTICE = "本钱包仅建议临时存放 PRL，请及时转出，不建议长期存放。"
GRAIN = Decimal("0.00000001")


class WalletError(Exception):
    pass


def money(value):
    """Accept decimal strings only; never silently round a monetary input."""
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9]\d{0,10})(?:\.\d{1,8})?", value):
        raise WalletError("金额须为最多 8 位小数的数字，不能使用科学计数法")
    amount = Decimal(value)
    grains = int(amount / GRAIN)
    if grains <= 0 or grains > 9223372036854775807:
        raise WalletError("金额必须大于零且在支持范围内")
    # Oyster's published RPC parses float64; reject values it cannot round-trip.
    if math.floor(float(amount) * 100000000 + 0.5) != grains:
        raise WalletError("金额超出钱包 RPC 的精度范围")
    return format(amount, ".8f")


def amount_text(value):
    return format(Decimal(str(value)), ".8f")


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def unb64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def default_key_file(parent):
    # Existing 1.1.0 wallets keep their key; never create a replacement elsewhere.
    legacy = Path(parent) / "wallet.key"
    return legacy if os.path.lexists(legacy) else Path(parent) / "wallet-secrets" / "wallet.key"


def private_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(str(tmp), str(path))
        directory = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if tmp.exists():
            tmp.unlink()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class WalletManager:
    def __init__(self, root, key_file, binary, port=54427):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from mnemonic import Mnemonic
        self.AESGCM, self.mnemonic = AESGCM, Mnemonic("english")
        self.root, self.key_file, self.binary = Path(root), Path(key_file), Path(binary)
        self.port = int(port)
        if not 1024 <= self.port <= 65535:
            raise WalletError("钱包本机端口无效")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        self.guard = os.open(str(self.root / "wallet.lock"), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(self.guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self.guard)
            raise WalletError("钱包目录已被另一个面板进程占用") from None
        self.lock = threading.RLock()
        self.proc = None
        self.closed = False
        self.db = None
        try:
            self.db = sqlite3.connect(str(self.root / "wallet.sqlite3"), check_same_thread=False, isolation_level=None)
            self.db.row_factory = sqlite3.Row
            os.chmod(self.root / "wallet.sqlite3", 0o600)
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=FULL;
                CREATE TABLE IF NOT EXISTS vault(id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS intents(id TEXT PRIMARY KEY, action TEXT, payload BLOB, status TEXT,
                    created INTEGER, expires INTEGER, txid TEXT DEFAULT '');
                UPDATE intents SET status='unknown' WHERE action='send' AND status='executing';
                UPDATE intents SET status='failed' WHERE status IN ('executing','verifying');
            """)
        except Exception:
            if self.db is not None:
                self.db.close()
            os.close(self.guard)
            raise

    def _key(self):
        if not self.key_file.exists():
            if self.db.execute("SELECT 1 FROM vault UNION ALL SELECT 1 FROM intents LIMIT 1").fetchone():
                raise WalletError("钱包加密密钥缺失，请恢复 wallet.key 备份；不会自动重建或覆盖钱包")
            self.key_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(str(self.key_file), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(secrets.token_bytes(32))
                stream.flush()
                os.fsync(stream.fileno())
        if self.key_file.is_symlink() or self.key_file.stat().st_mode & 0o077:
            raise WalletError("wallet.key 必须为独立的 0600 权限文件")
        key = self.key_file.read_bytes()
        if len(key) != 32:
            raise WalletError("钱包加密密钥无效，请恢复正确备份")
        return key

    def _seal(self, value, label):
        nonce = secrets.token_bytes(12)
        return nonce + self.AESGCM(self._key()).encrypt(nonce, json.dumps(value, ensure_ascii=False).encode(), label.encode())

    def _open(self, value, label):
        try:
            return json.loads(self.AESGCM(self._key()).decrypt(value[:12], value[12:], label.encode()))
        except WalletError:
            raise
        except Exception:
            raise WalletError("钱包数据无法解密，请检查加密密钥与备份，禁止覆盖原钱包") from None

    def config(self):
        row = self.db.execute("SELECT payload FROM vault WHERE id=1").fetchone()
        return self._open(row[0], "MinerHubX/vault/v1") if row else None

    def save(self, cfg):
        self.db.execute("INSERT OR REPLACE INTO vault VALUES(1,?)", (self._seal(cfg, "MinerHubX/vault/v1"),))

    def trusted_ids(self):
        with self.lock:
            cfg = self.config()
            return set(cfg["trusted"]) if cfg else set()

    def _rpc(self, cfg, method, params=(), timeout=12):
        allowed = {"walletlock", "walletpassphrase", "walletislocked", "getbalance", "listtransactions",
                   "getsyncprogress", "getnewaddress", "getaccountaddress", "validateaddress", "gettransaction"}
        if method not in allowed | {"sendtoaddress"}:
            raise WalletError("钱包 RPC 方法未授权")
        request_id = secrets.token_hex(12)
        # Emit exact decimal JSON numbers, not Python floats or numeric strings.
        encoded = ",".join(format(p, "f") if isinstance(p, Decimal) else json.dumps(p) for p in params)
        data = ('{"jsonrpc":"1.0","id":' + json.dumps(request_id) + ',"method":' + json.dumps(method) + ',"params":[' + encoded + ']}').encode()
        cert = self.root / "oyster" / "rpc.cert"
        if not cert.is_file():
            raise WalletError("钱包 RPC 证书尚未就绪")
        try:
            ctx = ssl.create_default_context(cafile=str(cert))
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
            request = urllib.request.Request("https://localhost:%d/" % cfg["port"], data=data, headers={
                "Content-Type": "application/json", "Authorization": "Basic " + base64.b64encode((cfg["rpc_user"] + ":" + cfg["rpc_password"]).encode()).decode()})
            with opener.open(request, timeout=timeout) as response:
                raw = response.read(4_000_001)
            if len(raw) > 4_000_000:
                raise ValueError("response too large")
            result = json.loads(raw, parse_float=Decimal)
            if result.get("id") != request_id or result.get("error"):
                raise WalletError("钱包 RPC 拒绝请求，请检查同步状态、余额或钱包日志")
            return result["result"]
        except WalletError:
            raise
        except Exception:
            raise WalletError("钱包 RPC 暂时不可用；如正在转账，请先核实交易记录") from None

    def _native_config(self, cfg):
        app = self.root / "oyster"
        app.mkdir(mode=0o700, exist_ok=True)
        lines = ["[Application Options]", "appdata=" + str(app), "usespv=1", "debuglevel=warn",
                 "username=" + cfg["rpc_user"], "password=" + cfg["rpc_password"],
                 "rpclisten=127.0.0.1:" + str(cfg["port"]), "walletpass=" + cfg["public_pass"],
                 "logdir=" + str(self.root / "logs")]
        if cfg["network"] != "mainnet":
            lines.append(cfg["network"] + "=1")
        path = app / "oyster.conf"
        private_write(path, ("\n".join(lines) + "\n").encode())
        return path

    def _stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        self.proc = None

    def _start(self, cfg):
        if not self.binary.is_file():
            raise WalletError("官方 Oyster 尚未安装，请重新运行面板安装脚本")
        if not self.proc or self.proc.poll() is not None:
            path = self._native_config(cfg)
            self.proc = subprocess.Popen([str(self.binary), "--configfile=" + str(path)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        for _ in range(40):
            if self.proc.poll() is not None:
                raise WalletError("Oyster 进程未能启动，请检查独立钱包目录中的日志")
            try:
                self._rpc(cfg, "walletislocked", timeout=1)
                return
            except WalletError:
                time.sleep(0.25)
        raise WalletError("Oyster 正在启动，请稍后刷新")

    @contextlib.contextmanager
    def _unlocked(self, cfg):
        self._rpc(cfg, "walletpassphrase", [cfg["private_pass"], 30])
        try:
            yield
        finally:
            try:
                self._rpc(cfg, "walletlock", timeout=3)
            except WalletError:
                # Do not leave an unlocked signer running after a failed lock RPC.
                self._stop()

    def _initialize(self, cfg):
        if not self.binary.is_file():
            raise WalletError("官方 Oyster 尚未安装，请重新运行面板安装脚本")
        path = self._native_config(cfg)
        native = list((self.root / "oyster").glob("*/wallet.db"))
        if not native:
            payload = {"PrivatePassphrase": cfg["private_pass"], "PublicPassphrase": cfg["public_pass"],
                       "Seed": cfg["mnemonic"], "Bday": str(cfg["birthday"])}
            try:
                result = subprocess.run([str(self.binary), "--configfile=" + str(path), "--createfromfile=/dev/stdin"],
                    input=json.dumps(payload).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=120, check=False, close_fds=True)
            except (OSError, subprocess.TimeoutExpired):
                raise WalletError("钱包初始化尚未完成，种子已加密保存，请使用“继续初始化”恢复") from None
            # stdout contains the mnemonic. Never log stdout/stderr or include it in errors.
            if result.returncode:
                raise WalletError("Oyster 创建钱包失败，种子已加密保存，请检查日志并继续初始化")
        self._start(cfg)
        with self._unlocked(cfg):
            cfg["address"] = self._rpc(cfg, "getaccountaddress", ["default"])
        cfg["state"] = "ready"
        self.save(cfg)
        return {"status": "complete", "address": cfg["address"], "message": "钱包已创建，请单独授权查看并备份助记词"}

    def _preflight(self, cfg, address, amount):
        if not self._rpc(cfg, "getsyncprogress").get("synced"):
            raise WalletError("钱包尚未同步完成，暂不能转出")
        if not self._rpc(cfg, "validateaddress", [address]).get("isvalid"):
            raise WalletError("收款地址无效或不属于当前网络")
        balance = Decimal(str(self._rpc(cfg, "getbalance", ["default", 1])))
        if balance <= Decimal(amount):
            raise WalletError("可用余额不足，需额外预留链上手续费")

    def prepare(self, action, body, context, login_keys):
        with self.lock:
            if not isinstance(action, str) or action not in {"create", "import", "recover", "resume", "seed", "seed_export", "send", "address", "trust_add", "trust_remove"}:
                raise WalletError("钱包操作无效")
            cfg = self.config()
            secret, summary = {}, {"action": action}
            if action in ("create", "import"):
                if cfg:
                    raise WalletError("面板已有钱包，禁止覆盖；未完成的创建请继续初始化")
                if not self.binary.is_file():
                    raise WalletError("请先安装官方 Oyster 后端")
                if body.get("network", "mainnet") not in ("mainnet", "testnet", "regtest"):
                    raise WalletError("钱包网络无效")
                seed = " ".join(str(body.get("mnemonic") or "").strip().lower().split()) if action == "import" else self.mnemonic.generate(strength=256)
                if not self.mnemonic.check(seed):
                    raise WalletError("请输入有效的英文 BIP39 助记词，并检查顺序与校验和")
                secret = {"wallet_id": secrets.token_hex(16), "network": body.get("network", "mainnet"), "created": int(time.time()),
                          "birthday": 0 if action == "import" else int(time.time()), "mnemonic": seed,
                          "private_pass": secrets.token_urlsafe(48), "public_pass": secrets.token_urlsafe(32),
                          "rpc_user": secrets.token_hex(16), "rpc_password": secrets.token_urlsafe(48),
                          "port": self.port, "state": "initializing", "trusted": {}, "address": ""}
                keys = login_keys
                summary.update(network=secret["network"], operation="创建临时钱包" if action == "create" else "导入临时钱包")
            else:
                if not cfg:
                    raise WalletError("请先创建或导入钱包")
                keys = cfg["trusted"]
                summary.update(network=cfg["network"], wallet_id=cfg["wallet_id"])
                if action == "recover":
                    phrase = " ".join(str(body.get("mnemonic") or "").strip().lower().split())
                    if not self.mnemonic.check(phrase) or not hmac.compare_digest(hashlib.sha256(phrase.encode()).digest(), hashlib.sha256(cfg["mnemonic"].encode()).digest()):
                        raise WalletError("恢复助记词不正确，不能恢复钱包授权")
                    keys = login_keys
                    summary.update(operation="通过离线助记词恢复授权，撤销原有钱包授权设备")
                elif action == "send":
                    if cfg["state"] != "ready":
                        raise WalletError("请先完成钱包初始化")
                    unresolved = self.db.execute("SELECT 1 FROM intents WHERE action='send' AND status IN ('executing','unknown') LIMIT 1").fetchone()
                    if unresolved:
                        raise WalletError("有转账结果尚未核实，禁止再次转出；请先刷新交易记录核实")
                    address = body.get("address")
                    if not isinstance(address, str) or not re.fullmatch(r"[A-Za-z0-9]{14,160}", address):
                        raise WalletError("请填写完整收款地址")
                    summary.update(address=address, amount=money(body.get("amount")), fee_rate=money(body.get("fee_rate")))
                    self._start(cfg)
                    self._preflight(cfg, address, summary["amount"])
                elif action == "trust_add":
                    target = body.get("credential_id")
                    if not isinstance(target, str) or target not in login_keys or target in cfg["trusted"]:
                        raise WalletError("请选择尚未获得钱包授权的登录 Passkey")
                    secret = {"target": target, "key": login_keys[target]}
                    summary.update(credential_id=target, name=login_keys[target]["name"])
                elif action == "trust_remove":
                    target = body.get("credential_id")
                    if not isinstance(target, str) or target not in cfg["trusted"] or len(cfg["trusted"]) <= 1:
                        raise WalletError("至少保留一个钱包授权 Passkey，不能移除最后一个")
                    summary.update(credential_id=target, name=cfg["trusted"][target]["name"])
                elif action not in ("seed", "seed_export", "address", "resume"):
                    raise WalletError("钱包操作无效")
            keys = {cid: key for cid, key in keys.items() if key["rp_id"] == context["rp_id"]}
            if not keys:
                raise WalletError("当前域名没有可用的钱包授权 Passkey；首次创建请先在设置中绑定 Passkey")
            ident, now = secrets.token_urlsafe(24), int(time.time())
            record = {"context": context, "summary": summary, "secret": secret, "keys": keys, "challenge": b64(secrets.token_bytes(64))}
            self.db.execute("DELETE FROM intents WHERE status='pending' AND expires<?", (now,))
            self.db.execute("INSERT INTO intents(id,action,payload,status,created,expires) VALUES(?,?,?,?,?,?)",
                (ident, action, self._seal(record, "intent/" + ident + "/" + action), "pending", now, now + 120))
            return ident, record

    def confirm(self, ident, credential, context, verifier, still_authed):
        with self.lock:
            row = self.db.execute("SELECT * FROM intents WHERE id=?", (ident,)).fetchone()
            if not row or row["status"] != "pending" or row["expires"] <= time.time():
                raise WalletError("授权已失效或操作已处理，请重新发起；不要重复发送转账")
            record = self._open(row["payload"], "intent/" + ident + "/" + row["action"])
            self.db.execute("UPDATE intents SET status='failed' WHERE id=?", (ident,))  # consume even invalid assertions
            if record["context"] != context or not still_authed():
                raise WalletError("登录状态或域名已变化，请重新登录并发起操作")
            cfg = self.config()
            action, summary = row["action"], record["summary"]
            if action not in ("create", "import") and (not cfg or cfg["wallet_id"] != summary["wallet_id"]):
                raise WalletError("钱包已变化，操作已取消")
            keys = record["keys"] if (action in ("create", "import") and not cfg) or action == "recover" else (cfg or {}).get("trusted", {})
            cid = credential.get("id") if isinstance(credential, dict) else None
            if not isinstance(cid, str) or cid not in keys:
                raise WalletError("此 Passkey 没有钱包授权；普通登录权限不能授权钱包操作")
            key = keys[cid]
            counter = verifier(credential, record["challenge"], key)
            if not still_authed():
                raise WalletError("登录已失效，操作已取消")
            if action in ("create", "import"):
                if cfg:
                    raise WalletError("钱包已存在，禁止覆盖")
                cfg = record["secret"]
                cfg["trusted"] = {cid: dict(key, sign_count=counter)}
                self.save(cfg)  # persist encrypted recovery material BEFORE invoking Oyster
            elif action == "recover":
                cfg["trusted"] = {cid: dict(key, sign_count=counter)}
                self.save(cfg)
                self.db.execute("UPDATE intents SET status='failed' WHERE status='pending' AND id<>?", (ident,))
            else:
                if cfg["wallet_id"] != summary["wallet_id"]:
                    raise WalletError("钱包已变化")
                cfg["trusted"][cid]["sign_count"] = counter
                self.save(cfg)
            self.db.execute("UPDATE intents SET status='executing' WHERE id=?", (ident,))
            try:
                result = self._perform(ident, action, cfg, record)
                state = result.get("status", "complete")
                self.db.execute("UPDATE intents SET status=?,txid=? WHERE id=?", (state, result.get("txid", ""), ident))
                return dict(result, intent_id=ident, action=action)
            except Exception:
                self.db.execute("UPDATE intents SET status='failed' WHERE id=? AND status='executing'", (ident,))
                raise

    def _perform(self, ident, action, cfg, record):
        summary = record["summary"]
        if action in ("create", "import", "resume"):
            return self._initialize(cfg)
        if action in ("seed", "seed_export"):
            return {"status": "complete", "mnemonic": cfg["mnemonic"], "hide_after": 30}
        if action == "recover":
            return {"status": "complete", "message": "钱包授权已恢复，原有钱包授权设备已撤销"}
        if action == "trust_add":
            cfg["trusted"][record["secret"]["target"]] = record["secret"]["key"]
            self.save(cfg)
            return {"status": "complete", "message": "已授予该 Passkey 钱包授权"}
        if action == "trust_remove":
            target = summary["credential_id"]
            if target not in cfg["trusted"] or len(cfg["trusted"]) <= 1:
                raise WalletError("不能移除最后一个钱包授权 Passkey")
            del cfg["trusted"][target]
            self.save(cfg)
            return {"status": "complete", "message": "已撤销该 Passkey 的钱包授权"}
        self._start(cfg)
        if action == "address":
            with self._unlocked(cfg):
                cfg["address"] = self._rpc(cfg, "getnewaddress", ["default", "bech32"])
            self.save(cfg)
            return {"status": "complete", "address": cfg["address"]}
        if action != "send":
            raise WalletError("钱包操作无效")
        if self.db.execute("SELECT 1 FROM intents WHERE action='send' AND status IN ('unknown','executing') AND id<>? LIMIT 1", (ident,)).fetchone():
            raise WalletError("其他转账结果尚未核实，禁止并发或重复发送")
        self._preflight(cfg, summary["address"], summary["amount"])
        invoked = False
        try:
            with self._unlocked(cfg):
                invoked = True
                txid = self._rpc(cfg, "sendtoaddress", [summary["address"], Decimal(summary["amount"]), Decimal(summary["fee_rate"])], timeout=45)
                if not isinstance(txid, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", txid):
                    raise WalletError("钱包未返回有效交易编号")
                # Persist the result before attempting to lock or returning HTTP.
                self.db.execute("UPDATE intents SET status='sent',txid=? WHERE id=?", (txid, ident))
                return {"status": "sent", "txid": txid, "message": "交易已提交，等待链上确认"}
        except Exception:
            if invoked:
                known = self.db.execute("SELECT status,txid FROM intents WHERE id=?", (ident,)).fetchone()
                if known["status"] == "sent":
                    return {"status": "sent", "txid": known["txid"], "message": "交易已提交，等待链上确认"}
                self.db.execute("UPDATE intents SET status='unknown' WHERE id=? AND status='executing'", (ident,))
                return {"status": "unknown", "message": "转账结果待核实，面板不会自动重发。请刷新交易记录核实后再操作。"}
            raise

    def status(self):
        with self.lock:
            cfg = self.config()
            out = {"configured": bool(cfg), "available": self.binary.is_file(), "notice": NOTICE}
            if not cfg:
                return out
            out.update(network=cfg["network"], state=cfg["state"], address=cfg["address"], created=cfg["created"],
                       trusted=[{"id": cid, "name": key["name"], "rp_id": key["rp_id"]} for cid, key in cfg["trusted"].items()])
            history = []
            for row in self.db.execute("SELECT * FROM intents WHERE action='send' AND status<>'pending' ORDER BY (status IN ('unknown','executing')) DESC,created DESC LIMIT 20").fetchall():
                data = self._open(row["payload"], "intent/" + row["id"] + "/send")
                history.append(dict(data["summary"], id=row["id"], status=row["status"], created=row["created"], txid=row["txid"]))
            out["outgoing"] = history
            out["blocked"] = any(row["status"] in ("unknown", "executing") for row in history)
            if cfg["state"] != "ready":
                return out
            try:
                self._start(cfg)
                out["sync"] = self._rpc(cfg, "getsyncprogress")
                out["locked"] = self._rpc(cfg, "walletislocked")
                out["balance"] = amount_text(self._rpc(cfg, "getbalance", ["default", 1]))
                out["total"] = amount_text(self._rpc(cfg, "getbalance", ["default", 0]))
                transactions = self._rpc(cfg, "listtransactions", ["*", 100, 0])
                out["transactions"] = [{key: (amount_text(value) if key in ("amount", "fee") else value)
                    for key, value in tx.items() if key in ("txid", "address", "amount", "fee", "time", "confirmations", "category")}
                    for tx in transactions]
                # Reconcile only a unique wallet-owned outgoing transaction; never resend.
                for pending in history:
                    if pending["status"] != "unknown":
                        continue
                    matches = {tx["txid"] for tx in out["transactions"] if tx.get("category") == "send"
                        and tx.get("address") == pending["address"] and abs(Decimal(tx.get("amount", "0"))) == Decimal(pending["amount"])
                        and tx.get("time", 0) >= pending["created"] - 5
                        and not self.db.execute("SELECT 1 FROM intents WHERE txid=? AND id<>?", (tx["txid"], pending["id"])).fetchone()}
                    if len(matches) == 1:
                        txid = matches.pop()
                        self.db.execute("UPDATE intents SET status='sent',txid=? WHERE id=? AND status='unknown'", (txid, pending["id"]))
                        pending.update(status="sent", txid=txid)
                out["blocked"] = any(row["status"] in ("unknown", "executing") for row in history)
            except WalletError as error:
                out["error"] = str(error)
            return out

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self._stop()
            self.db.close()
            os.close(self.guard)
