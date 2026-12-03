<div align="center">

# ⛏️ MinerHubX

**Self-hosted mining farm dashboard · a free HiveOS alternative**

Hashrate & temperature monitoring · Overclocking · Scheduled power on/off · Remote reboot/shutdown · Watchdog · Telegram alerts & bot

[中文](README.md) · [English](README_EN.md)

Maintained by **[Terry577](https://github.com/Terry577/MinerHubX)** · Original author: **LINGDU (零度解说)** · Blog <https://www.freedidi.com> · YouTube <https://www.youtube.com/@lingdujieshuo>

</div>

MinerHubX is based on [MinerHub](https://github.com/lingdujieshuo/MinerHub), adding farm-wide hashrate and total GPU power history charts while retaining the original MIT license and copyright notice.

---

![Rigs overview](docs/images/01-rigs.png)

> The dashboard UI is currently in Simplified Chinese; this guide names each screen in English.

## Contents

- [Why MinerHubX](#why-minerhub)
- [Features](#features)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Step 1: Deploy the dashboard](#step-1-deploy-the-dashboard)
- [Step 2: Connect your rigs](#step-2-connect-your-rigs)
  - [Option A: MinerHubX OS USB image (recommended)](#option-a-minerhub-os-usb-image-recommended)
  - [Option B: Install the agent on an existing Ubuntu](#option-b-install-the-agent-on-an-existing-ubuntu)
- [Step 3: Start mining](#step-3-start-mining)
- [User guide](#user-guide)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [Repository layout](#repository-layout)
- [License & disclaimer](#license--disclaimer)

## Why MinerHubX

HiveOS started charging extra, while a small farm only needs a handful of things: see hashrate and temperatures, overclock, power rigs on and off on a schedule, reboot them remotely when something breaks, and get notified.

MinerHubX uses a Python dashboard and rig agent. Version 1.1.0 adds a separate wallet module using official Oyster for synchronization and signing. Run it on your own server and keep custody of your data without a subscription.

- The core dashboard and agent use the Python standard library: no Docker or database server (data lives in SQLite). Passkeys in 1.0.4 use `webauthn`, installed automatically in an isolated Python environment by the dashboard installer. The agent gains no dependencies.
- For rigs there is **MinerHubX OS**, a minimal Ubuntu Server 24.04 with the NVIDIA driver, SRBMiner-MULTI and the agent built in. Flash it to a USB stick and boot.
- Out of the box it mines **Quantus (algorithm `quantus`)** and **Pearl (algorithm `pearlhash`)** with SRBMiner-MULTI. Any other algorithm supported by SRBMiner can be entered in a flight sheet.

## Features

| Area | What you get |
|---|---|
| **Monitoring** | Farm / rig / per-GPU hashrate, temperature, fan, power, core & memory clocks, efficiency, accepted/rejected shares, miner uptime; 24 h / 7 day charts; works well on phones |
| **Flight sheets** | Save "coin + pool + wallet" as a template and assign it to many rigs; `%RIG%` is replaced by the rig name; built-in templates for Quantus · Kryptex, Quantus · LuckyPool and Pearl · Kryptex |
| **Overclocking** | Locked core/memory clocks, core/memory offsets, power limit, fan; **HiveOS-style per-GPU values** (`1680 1560 1560 …`); works headless (applied via NVML) |
| **Remote control** | Start/stop mining, restart miner, reboot, shut down, Wake-on-LAN; bulk actions on selected rigs; live miner log |
| **Scheduler** | Power on, power off, start/stop mining or reboot at set times on chosen weekdays; one-click "daytime mining" template; power-on uses the motherboard RTC alarm plus WOL as a fallback |
| **Watchdog** | Restarts a crashed miner; restarts the miner after N minutes of zero hashrate; reboots the system if that keeps failing; stops on over-temperature and resumes when cool; detects lost GPUs; forces a reboot via sysrq if the system hangs |
| **Telegram** | Unexpected offline, back online, over-temperature, lost GPU, watchdog actions, hashrate drop, scheduler results, daily report; **bot commands**: `/status` `/rig` `/report` `/mine` `/stop` `/restart` `/reboot` `/shutdown` `/wake` `/mute` |
| **Security** | Secret URL suffix; login throttling and CAPTCHA; Passkey sign-in; 30-day remembered sessions and revocation; rigs authenticate with a Farm Key |
| **Temporary PRL wallet** | Create/import an English BIP39 wallet; balances, sync, receive QR, recent transactions, manual and threshold-based automatic sending; encrypted mnemonic storage; wallet Passkey authorization for manual operations and standing auto-transfer rules |
| **Offline tolerance** | If the dashboard or network goes down, rigs keep mining with their last configuration |

## Screenshots

| Flight sheet | Overclocking (per-GPU values) |
|---|---|
| ![Flight sheet](docs/images/02-flight-sheet.png) | ![Overclocking](docs/images/03-overclock.png) |

| Scheduler | Event log |
|---|---|
| ![Scheduler](docs/images/04-schedule.png) | ![Events](docs/images/05-events.png) |

| Telegram notifications / bot | Mobile |
|---|---|
| ![Telegram](docs/images/06-telegram.png) | <img src="docs/images/07-mobile.png" width="300"> |

## How it works

```
┌──────────────────────┐        HTTP(S)          ┌────────────────────────────┐
│  MinerHubX dashboard   │ ◀── heartbeat/stats ─── │  Rig 1: agent + SRBMiner    │
│  server.py + SQLite   │ ─── config/commands ──▶ │  Rig 2: agent + SRBMiner    │
│  (LAN box or VPS)     │                         │  … any number of rigs       │
└──────────┬───────────┘                         └────────────────────────────┘
           │ browser / phone                     ▲
           ▼                                     │ RTC alarm wake-up / Wake-on-LAN
          you  ──────── Telegram bot ─────────────┘
```

- The **agent** on each rig sends a heartbeat every 10 seconds with hashrate and sensor data, and picks up its flight sheet, overclock profile and pending commands.
- Every connection is **started by the rig**, so rigs need no public IP and no open ports.
- The agent starts and supervises the miner and runs the watchdog, thermal protection and scheduled shutdowns locally.

## Step 1: Deploy the dashboard

Use an Ubuntu / Debian machine: a small LAN box, one of your rigs, or a VPS. Full functionality requires Python 3.10+ (included in Ubuntu 22.04/24.04). The installer sets up the Passkey dependency automatically.

```bash
# 1. Get the code
git clone https://github.com/Terry577/MinerHubX.git
cd MinerHubX/server

# 2. Install (default port 8800; for another port: sudo bash install-server.sh 9000)
sudo bash install-server.sh
```

When it finishes, the installer prints:

- **The admin password.** Change it under Settings after logging in.
- **The dashboard URL with its security suffix**, e.g. `http://192.168.1.10:8800/a7k2m9x4q1/`. Bookmark it. The bare URL without the suffix returns 404, which protects against scanning and brute force.
- **The rig install command**, used in Option B.

Installed files:

| Path | Purpose |
|---|---|
| `/opt/minerhub-server/server.py`, `static/` | Dashboard program |
| `/opt/minerhub-server/data/minerhub.db` | Dashboard data only; wallet material requires a separate backup |
| `/opt/minerhub-server/wallet-data/` | Wallet database, encrypted recovery material, Oyster data, and operation journal |
| `/opt/minerhub-server/wallet-secrets/wallet.key` | Separate wallet encryption key, mode 0600; preserve securely with wallet backups. Existing 1.1.0 keys stay at their original path |
| systemd service `minerhub-server` | Starts on boot; logs via `journalctl -u minerhub-server -f` |

Maintenance:

```bash
# Reset the admin password
sudo MINERHUB_DATA=/opt/minerhub-server/data python3 /opt/minerhub-server/server.py passwd NEW_PASSWORD
# Change the security suffix ("off" disables it)
sudo MINERHUB_DATA=/opt/minerhub-server/data python3 /opt/minerhub-server/server.py entrance NEW_SUFFIX
# Upgrade: pull the latest code and run the installer again (data and password are kept)
cd MinerHubX && git pull && sudo bash server/install-server.sh
```

### Running it on a public VPS (optional)

1. Put a reverse proxy (Nginx, 1Panel, aaPanel …) in front of `127.0.0.1:8800` with HTTPS.
2. In the dashboard, set **Settings → Public URL** to `https://your-domain`. The rig install command then uses that address.
3. Do **not** expose port 8800 directly; open only 443.

## Step 2: Connect your rigs

Log in and copy the **Farm Key** from the Settings page. Rigs use this key to join your dashboard.

### Option A: MinerHubX OS USB image (recommended)

MinerHubX OS is a minimal Ubuntu Server 24.04 that **boots straight into mining from a USB stick**:

- NVIDIA driver (precompiled kernel modules, works on first boot), SRBMiner-MULTI and the MinerHubX agent are built in.
- Boots on Legacy BIOS and UEFI; any USB stick of 8 GB or more; the root partition grows to fill the stick on first boot.
- Tuned for USB sticks: logs and temp files in RAM, no swap, no automatic updates, kernel and driver versions pinned, automatic filesystem repair after power loss.

**1) Build the image**

The image is about 1.5 GB, so it is not stored in this repository; build it once yourself. You need an Ubuntu 22.04 / 24.04 x86_64 machine (VM, VPS or any Linux box) with about 15 GB free:

```bash
git clone https://github.com/Terry577/MinerHubX.git
cd MinerHubX/os
sudo SERVER=http://your-dashboard:8800 FARM_KEY=yourFarmKey bash build-image.sh
# Output: os/out/minerhub-os-DATE.img.xz
```

> `SERVER` and `FARM_KEY` are optional here; you can set them in the config file after flashing.
> More build options are in [os/README_EN.md](os/README_EN.md).

**2) Flash it**

Use [balenaEtcher](https://etcher.balena.io/) (it accepts `.img.xz` directly) or Rufus in DD image mode.

**3) Edit the config**

After flashing, a drive named **MINERHUB** appears on your computer. Open `minerhub.txt` in a text editor:

```ini
# Dashboard address reachable from the rig (WITHOUT the security suffix)
SERVER=http://192.168.1.10:8800
# Farm Key from the dashboard Settings page
FARM_KEY=yourFarmKey
# Rig name: empty = rig-<last 6 hex digits of the NIC MAC>
RIG_NAME=
# Console / SSH password for user "miner" - change the default
PASSWORD=minerhub
# Empty = DHCP (recommended)
STATIC_IP=
```

> Put comments on their own line, never after a value.

**4) Boot the rig from the stick**

Select the USB stick as the boot device in the BIOS. About a minute later, the rig shows up under **Rigs**.

> 💡 You can flash the same config onto as many sticks as you like; names are generated from the NIC MAC, so they never collide.
> ⚠️ After **swapping the motherboard** the MAC changes and the rig reappears under a new name. Set `RIG_NAME=` on each stick to keep a stable name.

**Recommended BIOS settings:**

- Disable Secure Boot; put the USB stick first in the boot order.
- On multi-GPU boards enable **Above 4G Decoding**. If GPUs go missing or the board hangs at POST, set the PCIe link speed to **Gen1 / Gen2**.
- **Restore on AC Power Loss = Power On**, so rigs come back after a power cut.
- For scheduled power-on: enable **Wake on RTC / Resume by RTC Alarm** (By OS) and **Wake on LAN**.

### Option B: Install the agent on an existing Ubuntu

Requirements: Ubuntu Server 22.04 / 24.04 with a working NVIDIA driver (`nvidia-smi` prints your GPUs). If the driver is missing, run `sudo ubuntu-drivers install && sudo reboot` first.

Copy the install command from **Settings** and run it on each rig. The rig name at the end is optional:

```bash
curl -fsSL http://your-dashboard:8800/dl/install-agent.sh | sudo bash -s -- http://your-dashboard:8800 <FARM_KEY> rig-01
```

The script installs dependencies, downloads the latest SRBMiner, installs the agent, enables it on boot, disables sleep and enables sysrq. The rig appears in the dashboard a few seconds later.

To upgrade SRBMiner, run the same command with `SRB_UPDATE=1` in front.

## Step 3: Start mining

1. **Create a flight sheet**: **Flight sheets → New**, click a quick template, enter your **wallet address** and save.
2. **Create an overclock profile** (optional): **Overclock → New**. See the overclocking notes below.
3. **Assign them**: open a rig's **Details → Config** and pick the flight sheet and overclock profile. The dashboard previews the final miner command line.
4. Click **Start mining**. Per-GPU hashrate appears after about 10 seconds.

## User guide

Switch between light and dark mode from the top-right button or login screen. Your browser remembers the choice; the first visit follows your system theme. On phones, a compact header, stacked metrics, and touch-friendly buttons keep rigs readable. Tap the GPU details button to expand individual GPU readings.

### Temporary PRL wallet (1.1.0)

> Use this wallet for temporary PRL storage only. Transfer funds out promptly; long-term storage is not recommended.

**1.1.1 fixes wallet status failures with systemd filesystem isolation.** Rerun the installer: it creates private `wallet-data/` and `wallet-secrets/` directories owned by the effective service user, and adds only those paths to `ReadWritePaths` in `30-wallet-storage.conf`. Existing deployment isolation is preserved. New master keys use `wallet-secrets/wallet.key`; existing 1.1.0 keys remain at the original path and are never moved or replaced. Custom wallet paths require corresponding service-user permissions and systemd write allowances.

**1.1.2 improves fees and synchronization.** Fast/standard/economy use the desktop wallet's Blockbook estimates for 1/10/25-block targets over HTTPS, cached for 60 seconds. Only the block target is sent, with no wallet address, amount, or seed. Rates are per KB; the actual transaction size determines the total fee, and confirmation targets are estimates. Unavailable/stale quotes are clearly marked; advanced users can enter a custom rate. Sync shows connected peers, network height, and separate header/filter/wallet-scan progress. An unknown target or disconnected peers never produces a fabricated percentage.

Rerun `sudo bash server/install-server.sh` after upgrading. The installer installs dependencies and a SHA-256-pinned official **Oyster v1.5.8** binary; installation does not create a wallet or transfer funds. Existing custom dashboard ports are preserved. Configure an HTTPS public URL, bind a login Passkey, and open **PRL Wallet** to create or import a wallet. New wallets use 24 English BIP39 words; valid 12/15/18/21/24-word English phrases can be imported. This supports Oyster's default account without an additional BIP39 passphrase. Imports scan from the beginning; wait for synchronization before sending.

The first Passkey approving wallet creation/import becomes a wallet-authorized device. Login Passkeys are not automatically wallet-authorized. Existing wallet authorization is required to add/remove wallet devices; the last device cannot be removed. A device with wallet authority cannot be deleted directly from login settings. If all wallet devices are lost or the domain changes, bind a new login Passkey, then recover wallet authorization using the offline mnemonic and the new Passkey. This revokes the old wallet authority list without replacing the wallet. `passkeys-reset` only resets login credentials and does not grant wallet authority.

Every manual send, mnemonic view/export, and authority change needs a new single-use Passkey assertion. Sending binds the destination, exact eight-decimal PRL amount and **PRL/kB fee rate** to the authorization. The rate is not an exact total fee; Oyster calculates the fee from actual transaction size. Submitted transactions still require on-chain confirmation. A timeout/crash leaves an uncertain operation blocked from further sends; the panel never retries it. Refresh reconciles only a unique matching wallet transaction. Otherwise verify the records or recover in the official wallet before attempting another transfer.

Mnemonic views hide after 30 seconds and on tab hiding/modal close; recovery words are not written to browser persistent storage. Exports are plaintext files intended for secure offline backup. The encrypted vault and operation contents use AES-256-GCM with a separate 0600 master-key file. Oyster runs as a separate managed process in SPV mode; its TLS RPC listens only on loopback port 54427 and its certificate is verified. Signing unlocks for at most 30 seconds and locks immediately afterward. Passkeys enforce application authorization; the server and encryption key remain part of the hot-wallet trust boundary.

Back up the offline mnemonic. Full instance recovery additionally requires `wallet-data/`, the separate `wallet.key`, and dashboard `data/`; stop the service before copying live database directories for a consistent backup. Losing the master key cannot be repaired by the login password. Optional environment variables: `MINERHUB_WALLET_DIR`, `MINERHUB_WALLET_KEY_FILE`, `MINERHUB_OYSTER`, `MINERHUB_WALLET_PORT`. Manual installs also need `python server/install-wallet.py server/bin/oyster`; `MINERHUB_SKIP_OYSTER=1` installs the dashboard without wallet creation support. Reference: [Oyster RPC](https://github.com/pearl-research-labs/pearl/blob/v1.5.8/wallet/docs/user/json-rpc.md).

### Threshold auto-transfer (1.2.0)

Under **PRL Wallet → Auto transfer**, set the threshold, destination and fast/standard/economy speed, enable the rule and save. The confirmation shows the complete address, threshold, exact amount per transfer, current rate and approved ceiling. An existing wallet Passkey must approve activation and every destination/threshold/speed change. This is standing authorization: the background worker checks confirmed spendable balance each minute, even with the browser closed or logged out. Turning it off needs only an authenticated session; already-submitted transactions cannot be cancelled.

Each transfer sends exactly the threshold, never the entire balance. A 10 PRL threshold sends 10 PRL when the balance also covers a separate 1 KB fee reserve at the chosen speed. The actual fee is charged additionally by Oyster based on the final transaction size; many small inputs may exceed 1 KB. Dynamic rates cannot exceed three times the rate approved when saving the rule. Stale/missing quotes, higher rates, disconnection or incomplete sync defer sending. The previous automatic transfer must have at least one confirmation before another is considered. Any uncertain manual or automatic send blocks further automation and is never automatically resent; the journal survives restarts and the worker reconciles uniquely matching history without an open browser.

Rules and runtime state are encrypted in the wallet database. Wallet-authority recovery or revoking the approving wallet device disables automation until approved again. Auto sends are labelled separately in the outgoing journal. Use a destination on the same PRL network and check exchange deposit minimums; Memo/Tag destinations are unsupported. New installations and upgrades leave automation disabled until explicitly configured and authorized.

### Farm trends

The top of the **Rigs** page shows farm-wide hashrate and total GPU power charts for 6 hours, 24 hours, 3 days, or 7 days. Hover over a data point to see its time and value. Hashrate is grouped by algorithm; power includes all rigs.

Charts use existing history, so no agent upgrade is needed. Power is the sum of GPU readings, excluding the motherboard, CPU, and PSU losses. Periods without reports appear as gaps.

### Flight sheets

| Field | Meaning |
|---|---|
| Algorithm | `quantus` or `pearlhash` (or any other SRBMiner algorithm) |
| Pool | `host:port` |
| Wallet | Your address; `address.%RIG%` works, and `%RIG%` becomes the rig name |
| Worker | Defaults to `%RIG%`; leave it empty if the pool wants the worker appended to the wallet |
| TLS | Tick for SSL pool ports |
| Extra arguments | Appended to the miner command line as-is, e.g. `--gpu-intensity 30` |

### Overclocking

- **One number** applies to every GPU in the rig.
- **Several numbers** (separated by spaces or commas) set each GPU in PCI slot order, e.g. `1680 1560 1560 1560` for a 3060 followed by 3060 Tis. If there are fewer values than GPUs, the last value is repeated.
- Empty = leave that setting alone.
- On Linux, **locked clocks + power limit** are more reliable than offsets. Keep "reset to defaults before starting the miner" ticked so old settings don't linger.
- Changes are applied automatically: the miner restarts by itself.

Starting points (RTX 30 series on Pearl; tune for stability on your own rigs):

| GPU | Core lock | Memory lock | Power limit |
|---|---|---|---|
| RTX 3060 | 1680 | 5001 | not set |
| RTX 3060 Ti | 1560 | 5001 | not set |
| RTX 3070 | 1560 | 5001 | not set |

### Scheduler

- Click **"Template: daytime mining (power on + off)"** to create a daily power-on and power-off pair. This suits time-of-use electricity tariffs and solar power.
- Actions: power on, power off, start mining, stop mining, restart miner, reboot. Target all rigs or a single rig, on any weekdays.
- **How scheduled power-on works:** a powered-off rig can't run the agent, so there are two layers. ① Before shutting down, the agent writes the next power-on time into the motherboard RTC alarm, which works even without network. ② At that time, the dashboard asks another online rig on the same LAN to send a Wake-on-LAN packet as a fallback. RTC wake and WOL must be enabled in the BIOS.
- The time zone is set under Settings; schedules run in that time zone.

### Watchdog and protection (Settings page)

| Setting | Effect |
|---|---|
| Over-temp stop °C / resume °C | Mining pauses when any GPU exceeds the stop temperature and resumes once it cools to the resume temperature |
| Restart miner after N minutes of zero hashrate | Recovers from a hung miner |
| Reboot after N miner restarts within 1 hour | Escalates to a system reboot (at most 3 per day) |
| Lost GPU detection | Alerts when a GPU has had no hashrate for 5 minutes (can be pushed to Telegram) |

### Telegram notifications and bot

1. In Telegram, message **@BotFather**, send `/newbot` and copy the bot token.
2. Open your bot and press **Start** (or add it to a group and send `/start` there).
3. In **Settings → Telegram**, paste the bot token, click **Get Chat ID**, save, then click **Send test**.
4. Tick the notification types you want. To control rigs from Telegram, enable **Allow bot commands**.

| Command | Action |
|---|---|
| `/status` | Farm overview |
| `/rig NAME` | One rig in detail |
| `/report` | Send the daily report now |
| `/mine` `/stop` `/restart` | Start mining / stop mining / restart miner |
| `/reboot` `/shutdown` | Reboot / shut down (asks for confirmation) |
| `/wake NAME or all` | Wake-on-LAN |
| `/mute HOURS` `/unmute` | Silence alerts / resume alerts |

The bot only answers the chat ID you configured. If your server cannot reach Telegram, put a reverse-proxy address in **API URL**.

### MinerHubX OS commands (SSH user `miner`)

| Command | Action |
|---|---|
| `mh status` | Rig name, IP, dashboard, agent/miner status, per-GPU temperature and power |
| `mh log` | Follow the miner log |
| `mh agent` | Agent log |
| `mh config` | Edit the USB config and apply it immediately |
| `mh update` | Download the latest agent from the dashboard and restart it |
| `mh update-srb [URL]` | Upgrade SRBMiner |

## Security

**1.0.4 Passkeys:** Configure a fixed HTTPS domain and save it as the dashboard public URL under Settings. Under **Settings → Passkey**, enter the current password, name the device, and add a passkey using the device's fingerprint, face, or PIN verification. Next time, choose **Sign in with Passkey**; the 30-day remember option still applies. You can bind multiple devices and see last-used times. Removing a credential requires the current password and revokes other devices' sessions. Passkey sign-in does not require an image CAPTCHA; password sign-in retains its existing CAPTCHA and rate limits.

Upgrade by rerunning `sudo bash server/install-server.sh` (append your existing port if customized). The installer configures a virtual environment and installs `server/requirements.txt`. For manual deployment with Python 3.10+, run `python3 -m venv .venv`, `.venv/bin/python -m pip install -r server/requirements.txt`, then `.venv/bin/python server/server.py`.

Passkeys are domain-bound and unavailable over ordinary HTTP or IP addresses; development on `http://localhost` is supported. Changing domains requires registering again. If a device is lost, sign in with the admin password and remove its credential. To remove every passkey and revoke every session, run `sudo MINERHUB_DATA=/opt/minerhub-server/data /opt/minerhub-server/venv/bin/python /opt/minerhub-server/server.py passkeys-reset` on the server. Changing the password alone preserves registered passkeys. References: [WebAuthn](https://www.w3.org/TR/webauthn-3/) and [Duo Labs py_webauthn](https://duo-labs.github.io/py_webauthn/).

In 1.0.3, three failed logins from one IP within ten minutes require a single-use image CAPTCHA; eight failures block further attempts until that window clears. Across all IPs, 20 failed/pending logins per minute trigger CAPTCHA and 50 trigger throttling. Challenges expire after three minutes and are bound to the source IP. Rate-limit records persist in SQLite across restarts.

"Keep signed in for 30 days" is checked by default. Without it, sessions last at most 24 hours and expire after 30 minutes without requests. Logout revokes the current session; password changes revoke all sessions. Upgrading to 1.0.3 requires signing in again. Password changes require the current password and a new password of 12–128 characters; existing passwords are preserved on upgrade.

Dashboard writes require same-origin JSON requests with `X-MinerHubX-Request: 1`; logout uses POST. Reverse proxies must overwrite client-IP headers and set `X-Forwarded-Proto`. Public deployments still require HTTPS.

- **The Farm Key is equivalent to root on your rigs** (it can send commands). Keep it private. If it leaks, regenerate it under Settings and reconfigure the rigs.
- Keep the **security suffix** enabled and change the initial admin password.
- On a public server, use an HTTPS reverse proxy and don't expose port 8800.
- Change the default MinerHubX OS password (`PASSWORD=` in `minerhub.txt`).
- Never post your Telegram bot token publicly.

## Troubleshooting

**Rig doesn't come online / shows offline**
1. Look for a rig with a **new name** under Rigs. Swapping the motherboard or NIC changes the name (see above).
2. Connect a monitor. After boot the console shows the rig name, IP and dashboard address. If it stops in the BIOS, check the boot order and the multi-GPU BIOS settings.
3. Over SSH, run `mh status`, `mh agent` or `journalctl -u minerhub-agent -n 50`.

**Missing GPUs / GPUs dropping out**
Run `nvidia-smi` and count the GPUs. Missing GPUs are usually a riser, cable or power issue. Boot with fewer cards, then add them back one at a time to find the faulty one.

**Per-GPU hashrate shows "—"**
In **Details → Miner log**, expand "SRBMiner API raw JSON" to check that the miner API is responding.

**Logs**

```bash
journalctl -u minerhub-agent -f          # agent on the rig
tail -f /var/log/minerhub/miner.log      # miner
journalctl -u minerhub-server -f         # dashboard
```

## Repository layout

```
MinerHubX/
├── server/                   Dashboard (copy to the dashboard server)
│   ├── server.py             Backend: API, scheduler, watchdog policy, Telegram
│   ├── install-server.sh     One-step install (/opt/minerhub-server + systemd)
│   └── static/
│       ├── index.html        Web UI (single file, mobile friendly)
│       └── dl/               Files rigs download from the dashboard
│           ├── agent.py          Rig agent
│           └── install-agent.sh  Rig install script
├── os/                       MinerHubX OS image builder
│   ├── build-image.sh        Build script (outputs os/out/*.img.xz)
│   ├── config-partition/     Template for the USB MINERHUB config partition
│   └── rootfs/               Files baked into the OS (boot config, systemd units, mh tool)
└── docs/images/              Screenshots
```

## License & disclaimer

Released under the [MIT License](LICENSE).

- MinerHubX **does not include any mining software**. SRBMiner-MULTI is published separately by its author, downloaded from its official GitHub at install time, and charges its own developer fee.
- Mining involves electricity costs, hardware wear and price risk, and overclocking can make systems unstable. Make sure mining is legal where you live. Use at your own risk.

---

<div align="center">

If MinerHubX helps you, please give it a ⭐ Star and follow the original author:

📝 Blog: **[freedidi.com](https://www.freedidi.com)** · 📺 YouTube: **[零度解说 @lingdujieshuo](https://www.youtube.com/@lingdujieshuo)**

</div>
