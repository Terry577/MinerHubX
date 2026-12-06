<div align="center">

# MinerHubX

**Your mining farm, in one clear view.**

A self-hosted NVIDIA mining dashboard for Linux and Windows rigs.<br>
Watch every GPU, tune your fleet, and keep control of your infrastructure.

**[Get started](#deploy-the-dashboard)** · **[中文文档](README_CN.md)** · **[Windows Agent](windows-agent/README.md)** · **[MIT License](LICENSE)**

`v1.3.2` · `English / 中文 / Русский` · `Dark & light` · `Mobile ready`

</div>

![MinerHubX farm overview: hashrate and power charts with per-GPU monitoring](docs/images/farm-overview-en.jpg)

<p align="center"><em>Actual v1.3.2 interface with local demo data. No real farm credentials or wallet information.</em></p>

## Built for daily use

- **See the whole farm.** Live rig health, hashrate and GPU power history, temperatures, fans and shares in one dashboard.
- **Find the card that needs attention.** Rank every GPU by hashrate, model, power or efficiency; filter by algorithm and jump straight to its rig.
- **Manage Linux and Windows together.** Native agents, flight sheets, per-GPU tuning, bulk actions, schedules and watchdog recovery.
- **Choose your view.** English by default, Chinese and Russian on demand; dark and light themes, with layouts that work on a phone.
- **Use an optional PRL temporary wallet.** Receive, send and set threshold-based automatic transfers, with Passkey approval for sensitive operations. Transfer funds out promptly; this is not intended for long-term storage.

Run the dashboard on your own Ubuntu/Debian host or VPS. Agents connect out to it. No Docker or separate database server is required.

<details>
<summary><strong>A closer look: GPU ranking in light mode</strong></summary>

![MinerHubX GPU list with algorithm filters and efficiency ranking](docs/images/gpu-list-en.jpg)

Every reported card keeps its rig name and GPU index. Missing and offline readings sort last instead of competing with live measurements.

</details>

## Contents

- [Features and support](#features-and-support)
- [Deploy the dashboard](#deploy-the-dashboard)
- [Connect rigs and start mining](#connect-rigs-and-start-mining)
- [Temporary PRL wallet](#temporary-prl-wallet)
- [Automatic transfers](#automatic-transfers)
- [Daily management](#daily-management)
- [Updates and maintenance](#updates-and-maintenance)
- [Data and backups](#data-and-backups)
- [Troubleshooting](#troubleshooting)
- [Repository layout](#repository-layout)
- [License and credits](#license-and-credits)

## Features and support

| Area | Current features |
|---|---|
| Languages | English (default), Chinese and Russian; switch at sign-in or in the header, with a remembered browser preference |
| Monitoring | Online status, rig/GPU hashrate, temperature, fans, GPU power, clocks, shares and miner uptime |
| GPU list | All reported GPUs ranked by hashrate, name, power or efficiency in either direction; search and algorithm/online filters |
| History | Farm hashrate and total GPU power over 6 hours, 24 hours, 3 days or 7 days; hashrate is grouped by algorithm |
| Flight sheets | Algorithms, pools, wallets and launch arguments; SRBMiner-MULTI, LDMiner and WildRig Multi |
| Rig operations | Per-GPU overclock settings, batch start/stop, miner/system restart, shutdown, logs and remote terminal |
| Scheduling and protection | Scheduled actions, RTC/WOL wake-up, miner supervision, zero-hashrate recovery and temperature protection |
| Notifications | Events, Telegram alerts, daily reports and bot commands |
| Authentication | Passwords, login throttling, conditional CAPTCHA, 30-day remembered sessions, Passkey sign-in and separate wallet authority |
| PRL wallet | Create/import, balances, sync progress, receive QR, three fee tiers, manual sends and mnemonic view/export |
| Auto transfer | Fixed threshold payments to an approved address, Passkey-authorized rules, immediate disable, fee protection and uncertainty handling |

### Requirements

| Component | Environment |
|---|---|
| Dashboard | Ubuntu/Debian with systemd and Python 3.10+; the installer creates an isolated Python environment |
| Rig agent | Intended for native Ubuntu 22.04/24.04, x86_64 and NVIDIA GPUs with a working `nvidia-smi` |
| Windows agent | Windows 10/11 x64 or Server 2016+; standalone EXE and Windows service; requires NVIDIA drivers and Windows miner binaries |
| MinerHubX OS | Buildable Ubuntu Server 24.04 rig image with Legacy BIOS/UEFI support |
| Wallet backend | Official Oyster v1.5.8, verified against a pinned SHA-256; automatic download supports Linux amd64/arm64 |

The [native Windows agent guide](windows-agent/README.md) covers installation, builds and compatibility. It connects to the same backend without WSL, Python or .NET. Windows scheduled power-on requires WOL; Linux RTC wake is unsupported. WSL is not a fully supported rig environment. Overclocking, fan control, RTC and WOL also depend on the GPU, driver, motherboard and network.

Power charts show the **sum of GPU power readings**, excluding the motherboard, CPU and PSU losses. They are not wall-power measurements. History is sampled each minute and retained for seven days; missing reports appear as gaps.

## Deploy the dashboard

### 1. Install

On the dashboard server:

```bash
git clone https://github.com/Terry577/MinerHubX.git
cd MinerHubX
sudo bash server/install-server.sh
```

The default port is `8800`. The first install generates an admin password and a secret URL suffix, then prints the dashboard address and rig connection details. Save the complete URL and change the initial password after signing in.

For a custom port, such as `9000`:

```bash
sudo bash server/install-server.sh 9000
```

The installer installs dependencies, configures the `minerhub-server` service and downloads Oyster. **Installation does not create a wallet, import a mnemonic or enable automatic transfers.** To skip the wallet binary:

```bash
sudo env MINERHUB_SKIP_OYSTER=1 bash server/install-server.sh
```

### 2. Configure HTTPS and the public URL

Basic monitoring can be used on a LAN. **Passkeys and wallet authorization require a fixed HTTPS domain.** Only local development permits `http://localhost`; IP addresses cannot be used for Passkey registration.

1. Configure an HTTPS reverse proxy to the dashboard port.
2. Set **Settings → Public URL** to your domain, such as `https://miner.example.com`, without the secret suffix.
3. Reopen the dashboard using its full HTTPS URL, including the secret suffix.
4. For public deployments, restrict access to the backend port and expose the reverse proxy. Forward the scheme correctly and overwrite client-IP headers at the proxy.

Keep admin passwords, Farm Keys, Telegram tokens and wallet backups private. Treat the Farm Key as a credential that can control rigs.

## Connect rigs and start mining

### Existing Ubuntu rigs

Confirm the NVIDIA driver and `nvidia-smi` work, then copy the rig install command from **Settings**. Replace the example URL and key:

```bash
curl -fsSL https://miner.example.com/dl/install-agent.sh | sudo bash -s -- https://miner.example.com 'YOUR_FARM_KEY' rig-01
```

Use the dashboard URL **without its secret suffix**. The final rig name is optional and defaults to the hostname; give different rigs distinct names.

The script installs dependencies, downloads SRBMiner-MULTI, installs the agent and systemd service, disables Linux sleep and enables sysrq. By default, agents report every ten seconds. Rigs initiate their connections and need neither public IPs nor inbound ports.

### MinerHubX OS

The repository provides an image builder; build the image yourself. From the project root on an Ubuntu 22.04/24.04 x86_64 build host:

```bash
sudo env SERVER='https://miner.example.com' FARM_KEY='YOUR_FARM_KEY' bash os/build-image.sh
```

Flash the `.img.xz` from `os/out/` to a USB drive. Edit `minerhub.txt` on the `MINERHUB` partition to check the server, Farm Key, rig name and login password. Boot the rig and assign a flight sheet in the dashboard.

The image includes the NVIDIA driver, SRBMiner-MULTI and agent. See the [MinerHubX OS guide](os/README_EN.md) for build options, boot settings and USB configuration.

### Start mining

1. Under **Flight sheets**, choose a miner and enter the algorithm, pool and wallet. `%RIG%` expands to the rig name.
2. Optionally create an overclock profile. A single number applies to all GPUs; space/comma-separated values apply per GPU.
3. Assign the flight sheet and profile under the rig's **Details → Config**, review the command preview and start mining.
4. Check hashrate, shares and logs before adjusting settings for stability.

The installer downloads SRBMiner by default; the agent downloads WildRig when selected. For LDMiner, first place a compatible Linux executable at `/opt/minerhub-server/static/dl/ldminer` on the dashboard server. Algorithms, hardware requirements and developer fees depend on the respective miner projects.

## Temporary PRL wallet

> **Use this wallet for temporary PRL storage only. Transfer funds out promptly; long-term storage is not recommended.** This is a hot wallet whose encrypted wallet material is held by the dashboard server. Passkeys authorize operations; they do not remove server custody.

### Create a wallet and authorize devices

1. Configure HTTPS and register a login Passkey under **Settings → Passkey**.
2. Open **PRL Wallet**, choose mainnet/testnet and create or import a wallet with Passkey verification.
3. The first Passkey approving creation/import receives wallet authority. **New login Passkeys do not automatically gain wallet authority**; an existing wallet Passkey must approve additional devices.
4. View and back up the mnemonic offline. Wait for sync before sending.

New wallets generate 24 English BIP39 words. Imports accept valid 12/15/18/21/24-word English phrases for Oyster's default account, without an additional BIP39 passphrase. The UI cannot switch an existing wallet's network or overwrite it.

Mnemonic view/export, manual transfers and wallet-authority changes each require a fresh wallet Passkey assertion. Mnemonic views hide after 30 seconds, modal close, page navigation or browser-tab hiding. Exported files are **plaintext backups** and must be kept securely.

### Sync and receiving

Oyster uses SPV mode, so no separate full node is required, but it needs connectivity to the PRL network. The sync panel shows peer count, network height and three stages: block headers, transaction filter data and wallet transaction scanning. The progress bar shows the current stage. Missing peers or an unknown target produce a waiting state, not a fabricated percentage. Balances may be incomplete before sync finishes.

Receiving provides the complete address and a locally generated QR code. Check the network. Imported wallets scan from the beginning, so initial synchronization can take longer.

### Fees and manual sending

| Tier | Estimated target |
|---|---|
| Fast | About 1 block |
| Standard | About 10 blocks |
| Economy | About 25 blocks |

Estimates use the desktop wallet's Blockbook source over HTTPS and are cached for 60 seconds. Queries send only the block target, never wallet addresses, amounts or recovery words. Advanced options allow a custom rate.

**A fee rate is the price per KB of transaction data, not the total transaction fee.** Oyster calculates the actual fee from transaction size and deducts it in addition to the amount sent. Block targets do not guarantee arrival times. The confirmation binds the complete destination, exact amount and rate before Passkey approval.

Uncertain results are never automatically resent. Check **On-chain transactions** and the **Outgoing journal** before attempting another payment.

### Recover wallet authority

If devices are lost or the domain changes, sign in with the admin password and register a new login Passkey. Recover wallet authority using **this wallet's offline mnemonic plus the new Passkey**. Old wallet devices are revoked, the wallet and funds remain, and auto-transfer is disabled.

A wallet-authorized Passkey cannot be removed directly from login settings. Revoke its wallet authority first; at least one wallet device must remain.

## Automatic transfers

Under **PRL Wallet → Auto transfer**, set the toggle, threshold, destination and speed, then save and verify with a wallet Passkey. This feature is off by default.

- **Fixed amount:** each transfer sends exactly the threshold, not the entire balance.
- **Background operation:** confirmed spendable balance is checked each minute, even when the browser is closed or the user is logged out.
- **Separate fee reserve:** the balance must also cover a 1 KB fee reserve at the selected speed. The actual transaction may exceed 1 KB; Oyster calculates the final fee.
- **Wait for confirmation:** the previous automatic transfer needs at least one confirmation before another is considered.
- **Approved changes:** enabling or changing the address, threshold or speed requires a new Passkey approval. Disabling needs no fresh Passkey and stops future transfers; already-submitted transactions cannot be cancelled.

For a `10 PRL` threshold, a balance of exactly `10 PRL` waits for additional fee funds. Once the threshold and fee reserve are covered, the worker sends `10 PRL`. If the remaining balance still qualifies, it can send another batch after the previous transaction confirms and a later check runs.

Saving a rule displays and fixes a rate ceiling of **three times the chosen tier's current quote**. Higher rates, invalid quotes, disconnection or incomplete sync defer sending. An uncertain manual or automatic transaction pauses automation. The worker only reconciles uniquely matching history; it never resends an uncertain operation. Rules and journal state are encrypted and persist across restarts.

Recovering wallet authority or revoking the device that approved the rule disables automation until approved again. The wallet page displays the saved rule and execution status; the journal labels manual and automatic sends separately.

The destination must be another wallet on the same PRL network. Check exchange deposit networks and minimums. **Memo/Tag destinations are unsupported; do not use addresses that require a deposit memo.**

## Daily management

- **Language:** choose English, 中文 or Русский from the sign-in page or header. First visits default to English. Your browser remembers the choice; switching reloads the interface while retaining your login and active tab. Unsaved forms prompt before switching, and an in-progress wallet authorization blocks the switch. Rig names, addresses, numeric values, commands and original logs retain their original content.

- **GPU list:** open the GPU List tab to see every reported GPU, including those on offline rigs. Click the name, hashrate, power or efficiency header, or use the sorting controls, to change the ranking and direction. Sorting controls also work on phones. Search models, rig names, IP addresses or GPU indices; filter by algorithm or rig availability, and click a rig name to open its details. Efficiency is per-GPU hashrate divided by GPU power; higher is better within the same algorithm. Offline/missing measurements appear as `—` and sort last. Stopped miners do not rank using stale hashrates. Only a dashboard update is required; existing agents remain compatible.
- **Theme and mobile UI:** switch light/dark themes from the login page or header. The browser remembers your selection; phone users can expand GPU details.
- **Overclocking:** core/memory locks and offsets, power limits and fan settings depend on the miner, GPU and driver. Do not copy settings blindly between GPU models.
- **Scheduling:** mining start/stop, miner restart, reboot, shutdown and wake tasks use the dashboard time zone. RTC needs motherboard support; WOL needs compatible NIC/BIOS/network settings. An online agent on the same LAN can relay a remote WOL request.
- **Watchdog:** configure temperature, recovery, zero-hashrate and repeated restart policies in Settings. Agents continue managing miners with their existing configuration while the dashboard is unavailable.
- **Telegram:** configure the bot token and Chat ID, test delivery and select event types. Bot commands include `/status`, `/rig`, `/report`, `/mine`, `/stop`, `/restart`, `/reboot`, `/shutdown`, `/wake`, `/mute` and `/unmute`.
- **Sign-in:** passwords or Passkeys are supported. Three failed password attempts from one source within ten minutes trigger CAPTCHA; per-source and global limits also apply. Remembered sessions can last 30 days; password changes revoke existing sessions.

## Updates and maintenance

### Update the dashboard

From the **root of your existing MinerHubX checkout**:

```bash
git pull
sudo bash server/install-server.sh
```

The installer updates code and dependencies and restarts the service while retaining data, passwords and the existing port. Existing systemd drop-ins are preserved; a separate drop-in grants writes only to the wallet storage directories. Custom wallet paths need corresponding permissions and `ReadWritePaths` entries.

Pulling code or refreshing the browser alone does not update the installed files under `/opt/minerhub-server`. Existing auto-transfer rules remain active; you can disable them before maintenance.

### Update agents and SRBMiner

After updating the dashboard, rerun the connection command from Settings on each rig. The existing SRBMiner binary is kept by default. To force its update, pass the environment variable to the script after `sudo`:

```bash
curl -fsSL https://miner.example.com/dl/install-agent.sh | sudo env SRB_UPDATE=1 bash -s -- https://miner.example.com 'YOUR_FARM_KEY' rig-01
```

MinerHubX OS provides `mh update` for the agent and `mh update-srb` for SRBMiner.

### Logs and administrative commands

```bash
# Dashboard server
sudo systemctl status minerhub-server
sudo journalctl -u minerhub-server -n 100 --no-pager

# Rig
sudo journalctl -u minerhub-agent -n 100 --no-pager
sudo tail -n 100 /var/log/minerhub/miner.log

# Print the dashboard URL and Farm Key; do not publish the output
sudo env MINERHUB_DATA=/opt/minerhub-server/data /opt/minerhub-server/venv/bin/python /opt/minerhub-server/server.py info
```

To reset a forgotten admin password on the dashboard server, replace the placeholder with your own 12–128-character password:

```bash
sudo env MINERHUB_DATA=/opt/minerhub-server/data /opt/minerhub-server/venv/bin/python /opt/minerhub-server/server.py passwd 'YOUR_NEW_PASSWORD'
```

`server.py entrance NEW_SUFFIX` changes the secret URL suffix. `server.py passkeys-reset` resets login Passkeys and revokes login sessions. Use the same virtual-environment Python and `MINERHUB_DATA` shown above. **Resetting login credentials does not recover/revoke wallet authority or replace disabling auto-transfer.**

## Data and backups

Default install paths:

| Path | Contents |
|---|---|
| `/opt/minerhub-server/` | Dashboard code, static files and Python environment |
| `/opt/minerhub-server/data/` | Dashboard SQLite data, including rigs, settings and authentication state |
| `/opt/minerhub-server/wallet-data/` | Encrypted wallet database, authority/rules, journal, Oyster data and logs |
| `/opt/minerhub-server/wallet-secrets/wallet.key` | Separate wallet encryption key, mode `0600` |
| `/opt/minerhub-server/bin/oyster` | Official wallet binary downloaded by the installer |
| `/opt/minerhub/agent.json` | Rig configuration, including server URL and Farm Key |
| `/var/log/minerhub/miner.log` | Miner log |

Deployments already using `/opt/minerhub-server/wallet.key` keep that file in place. A configured `MINERHUB_WALLET_KEY_FILE` takes precedence.

Mnemonics, wallet passwords, authority lists and rules use AES-256-GCM encryption, with a master key separate from the dashboard database. Oyster uses local-only TLS RPC on port `54427` by default; do not expose it publicly. The server and encryption key remain part of the hot wallet's trust boundary.

Two backup methods:

1. **Offline mnemonic:** export with a wallet Passkey and keep it offline. It can recover funds in a compatible official wallet.
2. **Complete instance:** disable auto-transfer and stop `minerhub-server`, then consistently copy `data/`, `wallet-data/` and the actual `wallet.key` in use. Restart afterward. Copying one SQLite file while the service runs is not a complete backup.

An admin password or Passkey cannot decrypt an existing wallet database after its master key is lost. Review auto-transfer rules before restoring a complete instance. Never put wallet directories, master keys or mnemonics in Git, public downloads or public backups.

Dashboard environment variables include `MINERHUB_HOST`, `MINERHUB_PORT`, `MINERHUB_DATA` and `MINERHUB_PUBLIC_URL`. Wallet overrides are `MINERHUB_WALLET_DIR`, `MINERHUB_WALLET_KEY_FILE`, `MINERHUB_OYSTER` and `MINERHUB_WALLET_PORT`. Restart the service after changing its environment.

## Troubleshooting

| Symptom | Check |
|---|---|
| Dashboard returns 404 | Use the complete secret URL from installation; `server.py info` prints it |
| Rig does not connect | Use the URL without its secret suffix, check the Farm Key and connectivity, and inspect agent logs |
| Passkey registration fails | Use the correct fixed HTTPS domain matching the public URL; ordinary HTTP/IP access is unsupported |
| Wallet storage is not writable | Rerun the dashboard installer; check service-user permissions and systemd allowances for custom paths. Do not delete wallet data |
| Sync remains at zero/waiting | Check peers and stages. Zero peers means no network connection yet; inspect DNS, outbound P2P and wallet logs |
| Balance is lower than expected | Check sync, unconfirmed/immature income, the network and the selected wallet |
| Auto-transfer has not run | Inspect balance, fee reserve, quote freshness/ceiling, previous confirmation count and unresolved transfers |
| Transfer times out or is uncertain | Check the journal first. Uncertain transfers are never automatically resent; a timeout does not prove failure |
| Missing GPU/hashrate data | Check `nvidia-smi`, miner logs and the miner API in rig details; distinguish hardware problems from telemetry issues |

## Repository layout

```text
MinerHubX/
├── server/
│   ├── server.py              Dashboard API, sign-in, tasks and notifications
│   ├── wallet_service.py      Wallet, authority rules and automatic transfers
│   ├── install-server.sh      Dashboard install/update
│   ├── install-wallet.py      Oyster download and verification
│   ├── requirements.txt       Dashboard dependencies
│   └── static/
│       ├── index.html         Main UI and themes
│       ├── locales.js         English / Russian message catalog; Chinese source text
│       ├── i18n.js            Language selection and presentation localization
│       ├── gpus.js            Farm-wide GPU ranking
│       ├── wallet.js          Wallet UI
│       └── dl/                Agent and rig installer
├── os/                        MinerHubX OS builder and configuration
├── tests/                     Offline checks
└── docs/images/               Reference screenshots
```

Translation maintenance is documented in [docs/localization.md](docs/localization.md).

## License and credits

MinerHubX is based on [MinerHub](https://github.com/lingdujieshuo/MinerHub) by LINGDU (零度解说), retains the original copyright notice and is released under the [MIT License](LICENSE).

Oyster and mining programs are maintained by their own projects and retain their respective licenses and terms; they are not covered by this project's MIT grant. Mining, overclocking and hot-wallet use involve hardware, operating costs and financial risk. Evaluate your setup and protect your keys.
