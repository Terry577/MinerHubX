"""Managed Oyster hot wallet. No generic RPC endpoint and no signing code here."""
import base64
import contextlib
import concurrent.futures
import copy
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
FEE_LEVELS = (("fast", "快速", 1), ("medium", "标准", 10), ("slow", "经济", 25))
FEE_URLS = {"mainnet": "https://blockbook.pearlresearch.ai", "testnet": "https://blockbook.testnet.pearlresearch.ai"}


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


class FeeEstimates:
    """Same public Blockbook estimates as Pearl Desktop; never send wallet data."""
    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {}

    def _fetch(self, base, blocks):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        request = urllib.request.Request(base + "/api/v1/estimatefee/" + str(blocks), headers={"User-Agent": "MinerHubX-Wallet"})
        with opener.open(request, timeout=4) as response:
            raw = response.read(16385)
        if len(raw) > 16384:
            raise ValueError("fee response too large")
        value = json.loads(raw, parse_float=Decimal)["result"]
        amount = Decimal(str(value))
        if not amount.is_finite() or amount <= 0 or amount > 1000:
            raise ValueError("invalid fee estimate")
        # Match the desktop wallet's minimum fee rate, without a silent fallback.
        return money(format(max(amount, Decimal("0.00001000")), "f"))

    def get(self, network):
        if network not in FEE_URLS:
            return {"available": False, "levels": [], "error": "当前网络没有公开手续费报价，可在高级选项中填写费率"}
        with self.lock:
            now = time.time()
            previous = self.cache.get(network)
            if previous and now < previous["retry_at"]:
                return copy.deepcopy(previous["data"])
            base = FEE_URLS[network]
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                    rates = list(pool.map(lambda item: self._fetch(base, item[2]), FEE_LEVELS))
                # A higher-priority tier must never suggest a lower fee.
                rates[1] = max(rates[1], rates[2], key=Decimal)
                rates[0] = max(rates[0], rates[1], key=Decimal)
                data = {"available": True, "stale": False, "network": network, "source": base,
                        "updated": int(time.time()), "levels": [{"id": level, "label": label, "blocks": blocks, "fee_rate": rate}
                        for (level, label, blocks), rate in zip(FEE_LEVELS, rates)]}
                retry = 60
            except Exception:
                data = copy.deepcopy(previous["data"]) if previous else {"available": False, "levels": [], "network": network, "source": base}
                data.update(stale=True, error="暂时无法取得官方网络报价，请稍后刷新；也可在高级选项中填写自定义费率")
                retry = 30
            self.cache[network] = {"retry_at": time.time() + retry, "data": data}
            return copy.deepcopy(data)


def sync_status(progress, stalled_for=0):
    def height(key):
        try:
            return max(0, int(progress.get(key, 0)))
        except (ValueError, TypeError, OverflowError):
            return 0
    headers, filters, blocks = (height(key) for key in ("header_height", "filter_header_height", "block_height"))
    peers, connections = height("best_peer_height"), height("connections")
    target = max(peers, headers, filters, blocks) if peers else None
    complete = bool(progress.get("synced"))
    stages = [{"id": ident, "label": label, "height": value,
               "percent": (min(99.9, round(value / target * 100, 1)) if value < target else 100) if target else None}
              for ident, label, value in (("headers", "区块头", headers), ("filters", "交易筛选数据", filters), ("wallet", "钱包扫描", blocks))]
    percent = None
    if not connections:
        stage, title = "connecting", "尚未连接到网络节点"
        detail = "当前连接 0 个节点，暂时无法获取最新区块。钱包会自动重连；若持续如此，请检查服务器 DNS 和出站 P2P 连接。"
    elif complete:
        stage, title, percent = "synced", "同步完成", 100
        detail = "余额和交易记录已更新，可以转账。"
    elif not target:
        stage, title = "discovering", "正在获取网络最新高度"
        detail = "已连接节点，正在获取同步目标；获取前无法计算百分比。"
    elif headers < target:
        stage, title, percent = "headers", "正在下载区块头 · 第 1/3 阶段", stages[0]["percent"]
        detail = "先获取区块目录，此时钱包扫描高度仍可能为 0。"
    elif filters < target:
        stage, title, percent = "filters", "正在同步交易筛选数据 · 第 2/3 阶段", stages[1]["percent"]
        detail = "正在筛选与本钱包有关的交易，随后更新余额。"
    elif blocks < target:
        stage, title, percent = "wallet", "正在扫描钱包交易 · 第 3/3 阶段", stages[2]["percent"]
        detail = "正在核对历史收付款；导入旧钱包首次扫描可能较久。"
    else:
        stage, title = "finalizing", "正在完成同步校验"
        detail = "区块已追上，等待钱包确认同步完成；完成后可转账。"
    if not complete and connections and stalled_for >= 120:
        detail += " 已超过 2 分钟没有推进，请检查节点连接和钱包日志。"
    return {"stage": stage, "title": title, "detail": detail, "percent": percent, "target": target,
            "connections": connections, "stages": stages, "stalled_for": stalled_for}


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
        self.fee_estimates = FeeEstimates()
        self.sync_observation = None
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
                CREATE TABLE IF NOT EXISTS auto_runtime(id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL);
                UPDATE intents SET status='unknown' WHERE action='send' AND status='executing';
                UPDATE intents SET status='failed' WHERE status IN ('executing','verifying');
            """)
            if "source" not in {row[1] for row in self.db.execute("PRAGMA table_info(intents)")}:
                self.db.execute("ALTER TABLE intents ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'")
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
        sync = self._rpc(cfg, "getsyncprogress")
        if sync.get("connections") == 0:
            raise WalletError("钱包尚未连接网络节点，请等待连接恢复后再转出")
        if not sync.get("synced"):
            raise WalletError("钱包尚未同步完成，暂不能转出")
        if not self._rpc(cfg, "validateaddress", [address]).get("isvalid"):
            raise WalletError("收款地址无效或不属于当前网络")
        balance = Decimal(str(self._rpc(cfg, "getbalance", ["default", 1])))
        if balance <= Decimal(amount):
            raise WalletError("可用余额不足，需额外预留链上手续费")

    def prepare(self, action, body, context, login_keys):
        # Price discovery must not hold the signer lock. The wallet/policy is
        # checked again below and the approved ceiling is frozen in the intent.
        quotes = None
        if action == "auto_config":
            with self.lock:
                initial = self.config()
                if not initial:
                    raise WalletError("请先创建钱包")
                initial_wallet, initial_revision = initial["wallet_id"], initial.get("auto", {}).get("revision", "")
                network = initial["network"]
            quotes = self.fee_estimates.get(network)
        with self.lock:
            if not isinstance(action, str) or action not in {"create", "import", "recover", "resume", "seed", "seed_export", "send", "address", "trust_add", "trust_remove", "auto_config"}:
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
                    level = body.get("fee_level", "custom")
                    labels = {ident: label for ident, label, _ in FEE_LEVELS}
                    if level not in (*labels, "custom"):
                        raise WalletError("请选择有效的转账速度")
                    summary["fee_option"] = labels.get(level, "自定义")
                    self._start(cfg)
                    self._preflight(cfg, address, summary["amount"])
                elif action == "auto_config":
                    if cfg["wallet_id"] != initial_wallet or cfg.get("auto", {}).get("revision", "") != initial_revision:
                        raise WalletError("自动转出规则已更新或关闭，请重新发起授权")
                    if cfg["state"] != "ready":
                        raise WalletError("请先完成钱包初始化")
                    if type(body.get("enabled")) is not bool:
                        raise WalletError("请选择是否启用自动转出")
                    address, threshold, level = body.get("address"), money(body.get("threshold")), body.get("fee_level")
                    if not isinstance(address, str) or not re.fullmatch(r"[A-Za-z0-9]{14,160}", address):
                        raise WalletError("请填写完整目标 PRL 地址")
                    quote = next((item for item in quotes.get("levels", []) if item["id"] == level), None)
                    if not quotes.get("available") or quotes.get("stale") or quotes.get("network") != cfg["network"] or not quote:
                        raise WalletError("请先取得所选转账速度的有效网络报价，再保存自动转出规则")
                    self._start(cfg)
                    validation = self._rpc(cfg, "validateaddress", [address])
                    if not validation.get("isvalid"):
                        raise WalletError("目标地址无效或不属于当前 PRL 网络")
                    if validation.get("ismine") or address == cfg["address"]:
                        raise WalletError("自动转出的目标必须是其他钱包，不能转回本钱包")
                    ceiling = money(format(Decimal(quote["fee_rate"]) * 3, ".8f"))
                    secret = {"policy": {"revision": secrets.token_hex(16), "enabled": body["enabled"],
                        "address": address, "threshold": threshold, "fee_level": level, "max_fee_rate": ceiling},
                        "expected_revision": cfg.get("auto", {}).get("revision", "")}
                    summary.update(auto_enabled="开启" if body["enabled"] else "关闭", address=address,
                        threshold=threshold, amount=threshold, fee_option=quote["label"], fee_rate=quote["fee_rate"], max_fee_rate=ceiling)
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
            if action == "auto_config" and cfg.get("auto", {}).get("revision", "") != record["secret"]["expected_revision"]:
                raise WalletError("自动转出规则已更新或关闭，请重新核对并验证")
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
                self._stop_auto(cfg, "钱包授权已恢复，请重新验证后启用自动转出")
                self.save(cfg)
                self.db.execute("UPDATE intents SET status='failed' WHERE status='pending' AND id<>?", (ident,))
            else:
                if cfg["wallet_id"] != summary["wallet_id"]:
                    raise WalletError("钱包已变化")
                cfg["trusted"][cid]["sign_count"] = counter
                if action == "auto_config":
                    record["secret"]["policy"].update(authorized_by=cid, approved_name=key["name"], updated=int(time.time()))
                self.save(cfg)
            self.db.execute("UPDATE intents SET status='executing' WHERE id=?", (ident,))
            try:
                result = self._perform(ident, action, cfg, record)
                state = result.get("status", "complete")
                self.db.execute("UPDATE intents SET status=?,txid=? WHERE id=?", (state, result.get("txid", ""), ident))
                return dict(result, intent_id=ident, action=action)
            except Exception as error:
                # An unexpected failure can occur after broadcasting but before
                # the journal is updated. Keep it unresolved for both send paths.
                state = "unknown" if action == "send" and not isinstance(error, WalletError) else "failed"
                self.db.execute("UPDATE intents SET status=? WHERE id=? AND status='executing'", (state, ident))
                raise

    def _perform(self, ident, action, cfg, record):
        summary = record["summary"]
        if action in ("create", "import", "resume"):
            return self._initialize(cfg)
        if action in ("seed", "seed_export"):
            return {"status": "complete", "mnemonic": cfg["mnemonic"], "hide_after": 30}
        if action == "recover":
            return {"status": "complete", "message": "钱包授权已恢复，原有钱包授权设备已撤销"}
        if action == "auto_config":
            cfg["auto"] = record["secret"]["policy"]
            self.save(cfg)
            self._set_auto_runtime("waiting" if cfg["auto"]["enabled"] else "disabled",
                "规则已授权，后台将在一分钟内检查余额" if cfg["auto"]["enabled"] else "自动转出已关闭", next_check=0)
            return {"status": "complete", "message": "自动转出规则已保存"}
        if action == "trust_add":
            cfg["trusted"][record["secret"]["target"]] = record["secret"]["key"]
            self.save(cfg)
            return {"status": "complete", "message": "已授予该 Passkey 钱包授权"}
        if action == "trust_remove":
            target = summary["credential_id"]
            if target not in cfg["trusted"] or len(cfg["trusted"]) <= 1:
                raise WalletError("不能移除最后一个钱包授权 Passkey")
            del cfg["trusted"][target]
            if cfg.get("auto", {}).get("authorized_by") == target:
                self._stop_auto(cfg, "自动转出授权设备已撤销，请重新验证规则")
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

    def _auto_runtime(self):
        row = self.db.execute("SELECT payload FROM auto_runtime WHERE id=1").fetchone()
        return self._open(row[0], "MinerHubX/auto-runtime/v1") if row else {}

    def _set_auto_runtime(self, state, message, **values):
        runtime = self._auto_runtime()
        runtime.update(state=state, message=message, **values)
        self.db.execute("INSERT OR REPLACE INTO auto_runtime VALUES(1,?)", (self._seal(runtime, "MinerHubX/auto-runtime/v1"),))

    def _stop_auto(self, cfg, message):
        # Invalidate pending policy changes even when the saved policy is off.
        policy = cfg.setdefault("auto", {})
        policy.update(enabled=False, revision=secrets.token_hex(16))
        self.save(cfg)
        self._set_auto_runtime("disabled", message, next_check=0)

    def disable_auto(self):
        with self.lock:
            cfg = self.config()
            if not cfg:
                raise WalletError("请先创建钱包")
            self._stop_auto(cfg, "自动转出已关闭，不再发起新转账")
            self.save(cfg)
            return {"auto": self._auto_public(cfg), "message": "自动转出已关闭；已提交的链上交易无法撤回"}

    def _auto_public(self, cfg):
        policy = cfg.get("auto", {})
        out = {key: value for key, value in policy.items() if key in (
            "enabled", "revision", "address", "threshold", "fee_level", "max_fee_rate", "approved_name", "updated")}
        out.setdefault("enabled", False)
        out["runtime"] = self._auto_runtime()
        return out

    def _reconcile_unknown(self, transactions):
        for row in self.db.execute("SELECT * FROM intents WHERE action='send' AND status='unknown'").fetchall():
            pending = self._open(row["payload"], "intent/" + row["id"] + "/send")["summary"]
            matches = {tx["txid"] for tx in transactions if tx.get("category") == "send"
                and tx.get("address") == pending["address"] and abs(Decimal(str(tx.get("amount", "0")))) == Decimal(pending["amount"])
                and tx.get("time", 0) >= row["created"] - 5
                and not self.db.execute("SELECT 1 FROM intents WHERE txid=? AND id<>?", (tx["txid"], row["id"])).fetchone()}
            if len(matches) == 1:
                self.db.execute("UPDATE intents SET status='sent',txid=? WHERE id=? AND status='unknown'", (matches.pop(), row["id"]))

    def auto_tick(self):
        """Execute only an encrypted, Passkey-approved standing policy."""
        with self.lock:
            cfg = self.config()
            policy = cfg.get("auto", {}) if cfg else {}
            if not policy.get("enabled"):
                return
            now = int(time.time())
            if self._auto_runtime().get("next_check", 0) > now:
                return
            revision, network = policy["revision"], cfg["network"]
            self._set_auto_runtime("checking", "正在检查余额、网络和上一笔转账", last_checked=now, next_check=now + 60)
        quotes = self.fee_estimates.get(network)
        with self.lock:
            cfg = self.config()
            policy = cfg.get("auto", {}) if cfg else {}
            if not policy.get("enabled") or policy.get("revision") != revision:
                return
            if policy.get("authorized_by") not in cfg["trusted"]:
                self._stop_auto(cfg, "授权设备已失效，请重新验证自动转出规则")
                self.save(cfg)
                return
            ident = None
            try:
                if cfg["state"] != "ready":
                    raise WalletError("等待钱包初始化完成")
                self._start(cfg)
                sync = self._rpc(cfg, "getsyncprogress")
                if not sync.get("synced") or sync.get("connections") == 0:
                    raise WalletError("等待网络连接和钱包同步完成")
                if self.db.execute("SELECT 1 FROM intents WHERE action='send' AND status='unknown' LIMIT 1").fetchone():
                    self._reconcile_unknown(self._rpc(cfg, "listtransactions", ["*", 100, 0]))
                if self.db.execute("SELECT 1 FROM intents WHERE action='send' AND status IN ('unknown','executing') LIMIT 1").fetchone():
                    self._set_auto_runtime("blocked", "有转账结果待核实，自动转出已暂停；不会重复发送")
                    return
                last = self.db.execute("SELECT id,txid FROM intents WHERE action='send' AND source='auto' AND status='sent' ORDER BY created DESC,rowid DESC LIMIT 1").fetchone()
                if last:
                    tx = self._rpc(cfg, "gettransaction", [last["txid"]])
                    confirmations = tx.get("confirmations", 0) if isinstance(tx, dict) else 0
                    if confirmations < 1:
                        self._set_auto_runtime("waiting_confirmation", "等待上一笔自动转账至少确认 1 次，再检查下一笔", last_txid=last["txid"])
                        return
                quote = next((item for item in quotes.get("levels", []) if item["id"] == policy["fee_level"]), None)
                if not quotes.get("available") or quotes.get("stale") or quotes.get("network") != network or not quote:
                    raise WalletError("等待有效网络手续费报价，不使用过期报价自动转出")
                rate = money(quote["fee_rate"])
                if Decimal(rate) > Decimal(policy["max_fee_rate"]):
                    raise WalletError("网络费率超过已授权上限，等待费率回落或重新验证规则")
                balance = Decimal(str(self._rpc(cfg, "getbalance", ["default", 1])))
                amount = policy["threshold"]
                if balance < Decimal(amount):
                    self._set_auto_runtime("waiting_balance", "可用余额尚未达到阈值", balance=amount_text(balance), fee_rate=rate)
                    return
                # A conservative 1 KB reserve is explicit in the approval UI.
                # Native coin selection determines the final size and fee.
                if balance < Decimal(amount) + Decimal(rate):
                    self._set_auto_runtime("waiting_fee", "余额已达阈值，正在等待额外手续费余额（按 1 KB 报价预留）", balance=amount_text(balance), fee_rate=rate)
                    return
                self._preflight(cfg, policy["address"], amount)
                ident = secrets.token_urlsafe(24)
                summary = {"action": "send", "network": network, "wallet_id": cfg["wallet_id"], "source": "auto",
                    "policy_revision": revision, "address": policy["address"], "amount": amount, "fee_rate": rate, "fee_option": quote["label"]}
                record = {"summary": summary}
                self.db.execute("INSERT INTO intents(id,action,payload,status,created,expires,source) VALUES(?,?,?,?,?,?,?)",
                    (ident, "send", self._seal(record, "intent/" + ident + "/send"), "executing", now, now, "auto"))
                result = self._perform(ident, "send", cfg, record)
                self.db.execute("UPDATE intents SET status=?,txid=? WHERE id=?", (result["status"], result.get("txid", ""), ident))
                self._set_auto_runtime("waiting_confirmation" if result["status"] == "sent" else "blocked",
                    "自动转账已提交，等待链上确认" if result["status"] == "sent" else "自动转账结果待核实，后续转出已暂停",
                    last_intent_id=ident, last_txid=result.get("txid", ""), fee_rate=rate)
                return dict(result, action="auto_send")
            except Exception as error:
                if ident is not None:
                    known = self.db.execute("SELECT status,txid FROM intents WHERE id=?", (ident,)).fetchone()
                    if known and known["status"] == "sent" and known["txid"]:
                        return {"status": "sent", "txid": known["txid"], "action": "auto_send"}
                    # Once execution was journaled, fail closed on any exception.
                    self.db.execute("UPDATE intents SET status='unknown' WHERE id=? AND status='executing'", (ident,))
                    self._set_auto_runtime("blocked", "自动转出执行中断，请核实交易记录；不会自动重发", last_intent_id=ident)
                    return {"status": "unknown", "action": "auto_send"}
                self._set_auto_runtime("waiting", str(error) if isinstance(error, WalletError) else "钱包暂时不可用，等待下次检查")

    def fees(self):
        with self.lock:
            cfg = self.config()
            network = cfg["network"] if cfg else None
        # External estimates must not block status, authorization, or the signer.
        return self.fee_estimates.get(network)

    def status(self):
        with self.lock:
            cfg = self.config()
            out = {"configured": bool(cfg), "available": self.binary.is_file(), "notice": NOTICE}
            if not cfg:
                return out
            out.update(network=cfg["network"], state=cfg["state"], address=cfg["address"], created=cfg["created"],
                       trusted=[{"id": cid, "name": key["name"], "rp_id": key["rp_id"]} for cid, key in cfg["trusted"].items()])
            out["auto"] = self._auto_public(cfg)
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
                heights = tuple(out["sync"].get(key, 0) for key in ("header_height", "filter_header_height", "block_height"))
                now = time.monotonic()
                if self.sync_observation is None or self.sync_observation[0] != heights:
                    self.sync_observation = (heights, now)
                out["sync_status"] = sync_status(out["sync"], int(max(0, now - self.sync_observation[1])))
                out["locked"] = self._rpc(cfg, "walletislocked")
                out["balance"] = amount_text(self._rpc(cfg, "getbalance", ["default", 1]))
                out["total"] = amount_text(self._rpc(cfg, "getbalance", ["default", 0]))
                transactions = self._rpc(cfg, "listtransactions", ["*", 100, 0])
                out["transactions"] = [{key: (amount_text(value) if key in ("amount", "fee") else value)
                    for key, value in tx.items() if key in ("txid", "address", "amount", "fee", "time", "confirmations", "category")}
                    for tx in transactions]
                self._reconcile_unknown(out["transactions"])
                for pending in history:
                    if pending["status"] == "unknown":
                        row = self.db.execute("SELECT status,txid FROM intents WHERE id=?", (pending["id"],)).fetchone()
                        pending.update(status=row["status"], txid=row["txid"])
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
