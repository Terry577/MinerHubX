#!/usr/bin/env bash
# =====================================================================
#  MinerHubX 面板端安装（任意一台 Ubuntu/Debian：局域网小主机、某台矿机或 VPS 都行）
#  用法：把整个 server 目录上传后，在 server 目录里执行：
#    sudo bash install-server.sh [端口，默认 8800]
# =====================================================================
set -euo pipefail
[ "$(id -u)" = "0" ] || { echo "请用 root 或 sudo 运行"; exit 1; }
PORT="${1:-}"
if [ -z "$PORT" ] && [ -f /etc/systemd/system/minerhub-server.service ]; then
  PORT="$(sed -n 's/^Environment=MINERHUB_PORT=//p' /etc/systemd/system/minerhub-server.service | head -n 1)"
fi
PORT="${PORT:-8800}"
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] && ((10#$PORT >= 1 && 10#$PORT <= 65535)) || { echo "端口必须为 1～65535"; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
DST=/opt/minerhub-server

command -v python3 >/dev/null || { apt-get update -qq && apt-get install -y -qq python3; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "MinerHubX Passkey 需要 Python 3.10+（Ubuntu 22.04/24.04 自带）"; exit 1; }
mkdir -p "$DST/data"
if ! python3 -m venv "$DST/venv"; then
  apt-get update -qq
  apt-get install -y -qq python3-venv
  python3 -m venv "$DST/venv"
fi
PY="$DST/venv/bin/python"
cp -f "$SRC/requirements.txt" "$DST/"
"$PY" -m pip install --disable-pip-version-check -r "$DST/requirements.txt"
cp -f "$SRC/server.py" "$DST/"
cp -f "$SRC/wallet_service.py" "$SRC/install-wallet.py" "$DST/"
if [ "${MINERHUB_SKIP_OYSTER:-0}" != "1" ]; then
  "$PY" "$DST/install-wallet.py" "$DST/bin/oyster"
fi
rm -rf "$DST/static" && cp -r "$SRC/static" "$DST/"

FIRST=0
[ -f "$DST/data/minerhub.db" ] || FIRST=1
if [ "$FIRST" = "1" ]; then
  PW="$(python3 -c 'import secrets;print(secrets.token_urlsafe(9))')"
  MINERHUB_DATA="$DST/data" "$PY" "$DST/server.py" passwd "$PW" >/dev/null
  ENT="$(python3 -c 'import secrets,string;a=string.ascii_lowercase+string.digits;print("".join(secrets.choice(a) for _ in range(14)))')"
  MINERHUB_DATA="$DST/data" "$PY" "$DST/server.py" entrance "$ENT" >/dev/null
fi

cat > /etc/systemd/system/minerhub-server.service <<EOF
[Unit]
Description=MinerHubX Server (mining farm dashboard)
After=network-online.target

[Service]
Environment=MINERHUB_PORT=$PORT
Environment=MINERHUB_DATA=$DST/data
ExecStart=$PY $DST/server.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
# Keep existing deployment sandboxing. Only the two wallet storage directories
# need writes; application code and the rest of /opt can remain read-only.
SERVICE_USER="$(systemctl show minerhub-server -p User --value)"
SERVICE_USER="${SERVICE_USER:-root}"
SERVICE_GROUP="$(systemctl show minerhub-server -p Group --value)"
SERVICE_GROUP="${SERVICE_GROUP:-$(id -gn "$SERVICE_USER")}"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$DST/wallet-data" "$DST/wallet-secrets"
mkdir -p /etc/systemd/system/minerhub-server.service.d
cat > /etc/systemd/system/minerhub-server.service.d/30-wallet-storage.conf <<EOF
[Service]
ReadWritePaths=$DST/wallet-data $DST/wallet-secrets
EOF
systemctl daemon-reload
systemctl enable minerhub-server >/dev/null 2>&1
systemctl restart minerhub-server
sleep 1

IP="$(hostname -I | awk '{print $1}')"
echo
echo "✅ MinerHubX 面板已启动（请收藏下面带后缀的地址）"
[ "$FIRST" = "1" ] && echo "   管理员密码： $PW   （请登录后在【设置】里修改）"
MINERHUB_DATA="$DST/data" MINERHUB_PORT="$PORT" MINERHUB_PUBLIC_URL="http://$IP:$PORT" "$PY" "$DST/server.py" info
echo "   忘记密码： sudo MINERHUB_DATA=$DST/data python3 $DST/server.py passwd 新密码"
echo "   改安全入口：sudo MINERHUB_DATA=$DST/data python3 $DST/server.py entrance 新后缀"
