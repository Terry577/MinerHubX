<div align="center">

# ⛏️ MinerHubX

**自建矿场监控面板 · 免费的 HiveOS 替代方案**

监控算力和温度 · 超频 · 定时开关机 · 远程重启/关机 · 看门狗 · Telegram 告警与机器人

[中文](README.md) · [English](README_EN.md)

维护：**[Terry577](https://github.com/Terry577/MinerHubX)** · 原作者：**零度解说（LINGDU）** · 博客 <https://www.freedidi.com> · YouTube <https://www.youtube.com/@lingdujieshuo>

</div>

MinerHubX 基于 [MinerHub](https://github.com/lingdujieshuo/MinerHub) 开发，新增矿场总算力与总 GPU 功耗历史曲线，保留原项目的 MIT 许可证与版权声明。

---

![矿机总览](docs/images/01-rigs.png)

## 目录

- [为什么做这个项目](#为什么做这个项目)
- [功能一览](#功能一览)
- [截图](#截图)
- [工作原理](#工作原理)
- [第一步：部署面板](#第一步部署面板)
- [第二步：接入矿机](#第二步接入矿机)
  - [方式 A：MinerHubX OS U 盘系统（推荐）](#方式-aminerhub-os-u-盘系统推荐)
  - [方式 B：在已有 Ubuntu 上安装 Agent](#方式-b在已有-ubuntu-上安装-agent)
- [第三步：开始挖矿](#第三步开始挖矿)
- [功能使用教程](#功能使用教程)
- [安全建议](#安全建议)
- [常见问题与排查](#常见问题与排查)
- [目录结构](#目录结构)
- [许可证与免责声明](#许可证与免责声明)

## 为什么做这个项目

HiveOS 开始额外收费，而小矿场真正需要的功能其实不多：看算力、看温度、超频、定时开关机、出问题能远程重启并且收到通知。

MinerHubX 用 Python 面板和矿机 Agent 管理矿场；1.1.0 新增独立的钱包模块，复用官方 Oyster 同步和签名。部署在自己的服务器上，数据由你保管，没有订阅费。

- 基础面板和 Agent 使用 Python 标准库，不需要 Docker 或数据库服务（数据存在 SQLite 文件里）。1.0.4 的 Passkey 使用 `webauthn` 校验库，面板安装脚本会自动在独立 Python 环境中安装；Agent 不增加依赖。
- 矿机端提供现成的 **MinerHubX OS**：基于 Ubuntu Server 24.04，集成 NVIDIA 驱动、SRBMiner-MULTI 和 Agent，刻进 U 盘就能开机挖矿。
- 当前支持用 SRBMiner-MULTI 挖 **Quantus（算法 `quantus`）** 和 **Pearl（算法 `pearlhash`）**，飞行表里也可以填其它 SRBMiner 支持的算法。
- 飞行表可选矿工程序：SRBMiner-MULTI、LDMiner（Quantus 0 抽水）、**WildRig Multi**（Pearl 0 抽水，配合 pearlhash.xyz 矿池）。选 WildRig 时 Agent 会自动从作者 GitHub 下载 Linux 版。

## 功能一览

| 模块 | 功能 |
|---|---|
| **监控** | 整场 / 单机 / 单卡算力，温度、风扇、功耗、核心与显存频率、能效、份额 A/R、矿工运行时长；24 小时 / 7 天曲线；手机网页同样好用 |
| **飞行表** | 选好「挖什么币、去哪个矿池、打到哪个钱包」存为模板，一键分配给多台矿机；`%RIG%` 自动替换为矿机名；内置 Quantus · Kryptex / Quantus · LuckyPool / Pearl · Kryptex 模板 |
| **超频** | 核心锁频、显存锁频、核心/显存偏移、功耗墙、风扇；**支持 HiveOS 风格逐卡写法**（`1680 1560 1560 …`）；无桌面也能用（通过 NVML 写入） |
| **远程操作** | 启动/停止挖矿、重启矿工、重启系统、关机、网络唤醒（WOL）；可多选批量操作；在线查看矿工日志 |
| **定时任务** | 每天/每周指定时间开机、关机、启动/停止挖矿、重启；「白天挖矿」模板一键生成；定时开机用主板 RTC 闹钟 + WOL 双重保障 |
| **看门狗** | 矿工崩溃自动拉起；零算力 N 分钟重启矿工；反复无效则重启系统；超温停机、降温自动恢复；掉卡检测；系统卡死时用 sysrq 强制重启 |
| **Telegram** | 意外离线、恢复在线、超温、掉卡、看门狗动作、算力明显下降、定时任务结果、每日日报；**机器人命令**：`/status` `/rig` `/report` `/mine` `/stop` `/restart` `/reboot` `/shutdown` `/wake` `/mute` |
| **安全** | 安全入口后缀；登录失败限速与验证码；Passkey 通行密钥登录；30 天保持登录与会话撤销；Farm Key 鉴权矿机 |
| **PRL 临时钱包** | 创建 / 导入英文 BIP39 钱包、余额与同步状态、收款二维码、最近 100 条交易、手动 / 阈值自动转出；查看 / 导出助记词与手动转账单独验证钱包 Passkey，自动转出规则需 Passkey 授权；登录凭据不自动获得钱包授权 |
| **断网容错** | 面板挂了或断网，矿机照常按最后一次配置继续挖 |

## 截图

| 飞行表 | 超频（支持逐卡写法） |
|---|---|
| ![飞行表](docs/images/02-flight-sheet.png) | ![超频](docs/images/03-overclock.png) |

| 定时任务 | 事件日志 |
|---|---|
| ![定时任务](docs/images/04-schedule.png) | ![事件](docs/images/05-events.png) |

| Telegram 通知 / 机器人 | 手机端 |
|---|---|
| ![Telegram](docs/images/06-telegram.png) | <img src="docs/images/07-mobile.png" width="300"> |

## 工作原理

```
┌──────────────────────┐        HTTP(S)         ┌────────────────────────────┐
│  MinerHubX 面板        │ ◀──── 心跳 / 上报 ──── │  矿机 1：Agent + SRBMiner   │
│  server.py + SQLite   │ ───── 下发配置/命令 ──▶ │  矿机 2：Agent + SRBMiner   │
│  （局域网主机或 VPS）  │                        │  …… 任意多台                │
└──────────┬───────────┘                        └────────────────────────────┘
           │ 浏览器 / 手机访问                  ▲
           ▼                                    │ 主板 RTC 定时唤醒 / WOL 网络唤醒
       你（管理员） ──── Telegram 机器人 ─────────┘
```

- 矿机上的 **Agent** 每 10 秒向面板发心跳，上报算力、温度等数据，同时取回飞行表、超频和待执行的命令。
- 所有连接都由矿机**主动发起**，矿机不需要公网 IP，也不用开放任何端口。
- Agent 负责启动和守护矿工进程，并在本地执行看门狗、超温保护和定时关机。

## 第一步：部署面板

面板可以装在 Ubuntu / Debian 上：局域网小主机、其中一台矿机，或者 VPS 都行。完整功能需要 Python 3.10+（Ubuntu 22.04/24.04 自带），安装脚本自动安装 Passkey 依赖，资源占用很小。

```bash
# 1. 下载项目
git clone https://github.com/Terry577/MinerHubX.git
cd MinerHubX/server

# 2. 一键安装（默认端口 8800；要换端口就写 sudo bash install-server.sh 9000）
sudo bash install-server.sh
```

安装完成后，终端会打印出：

- **管理员密码**：登录后请到【设置】里修改。
- **带安全后缀的面板地址**，例如 `http://192.168.1.10:8800/a7k2m9x4q1/`。请收藏这个地址，直接访问不带后缀的地址会返回 404，这是为了防止被扫描和爆破。
- **矿机安装命令**：在方式 B 中使用。

安装后的文件位置：

| 路径 | 说明 |
|---|---|
| `/opt/minerhub-server/server.py`、`static/` | 面板程序 |
| `/opt/minerhub-server/data/minerhub.db` | 面板数据（SQLite），不包含钱包密钥；钱包需另行备份 |
| `/opt/minerhub-server/wallet-data/` | 独立钱包数据库、加密助记词、Oyster 钱包及交易操作记录 |
| `/opt/minerhub-server/wallet-secrets/wallet.key` | 独立钱包加密主密钥，0600 权限，必须与钱包数据一起妥善备份；已有 1.1.0 的 `wallet.key` 保留原位置 |
| systemd 服务 `minerhub-server` | 开机自启，`journalctl -u minerhub-server -f` 查看日志 |

常用维护命令：

```bash
# 忘记密码
sudo MINERHUB_DATA=/opt/minerhub-server/data python3 /opt/minerhub-server/server.py passwd 新密码
# 修改安全入口后缀（写 off 关闭后缀）
sudo MINERHUB_DATA=/opt/minerhub-server/data python3 /opt/minerhub-server/server.py entrance 新后缀
# 升级面板：拉取最新代码后重新执行安装脚本（数据和密码会保留）
cd MinerHubX && git pull && sudo bash server/install-server.sh
```

### 放在公网 VPS 上（可选）

1. 用 Nginx、1Panel、宝塔等建一个反向代理站点，指向 `127.0.0.1:8800`，并开启 HTTPS。
2. 到面板【设置 → 面板对外地址】填 `https://你的域名`，之后生成的矿机安装命令会自动使用这个地址。
3. 防火墙**不要**直接对外开放 8800 端口，只开放 443。

## 第二步：接入矿机

先登录面板，在【设置】页复制 **Farm Key**。矿机凭这个密钥接入你的面板。

### 方式 A：MinerHubX OS U 盘系统（推荐）

MinerHubX OS 是一个精简的 Ubuntu Server 24.04，**刻进 U 盘就能开机挖矿**：

- 集成 NVIDIA 驱动（预编译内核模块，开机即用）、SRBMiner-MULTI 和 MinerHubX Agent。
- 支持 Legacy BIOS 和 UEFI，8 GB 及以上 U 盘都能用，首次开机会自动扩容到整个 U 盘。
- 专门为 U 盘做了优化：日志和临时文件放在内存里；没有 swap；关闭自动更新；锁定内核和驱动版本；意外断电后开机自动修复文件系统。

**1）构建镜像**

镜像约 1.5 GB，不放在仓库里，需要自己构建一次。准备一台 Ubuntu 22.04 / 24.04 x86_64 机器（虚拟机、VPS 或任意一台 Linux 主机都行），留出约 15 GB 空闲空间：

```bash
git clone https://github.com/Terry577/MinerHubX.git
cd MinerHubX/os
sudo SERVER=http://你的面板地址:8800 FARM_KEY=你的FarmKey bash build-image.sh
# 产物：os/out/minerhub-os-日期.img.xz
```

> `SERVER` 和 `FARM_KEY` 也可以不填，刻好 U 盘后再改配置文件。
> 国内网络建议加上 `MIRROR=http://mirrors.aliyun.com/ubuntu`。更多参数见 [os/README.md](os/README.md)。

**2）刻录 U 盘**

用 [balenaEtcher](https://etcher.balena.io/)（可以直接选 `.img.xz`）或 Rufus（选 DD 镜像模式）把镜像刻到 U 盘。

**3）修改配置**

刻完后，电脑上会多出一个名为 **MINERHUB** 的盘。用记事本打开里面的 `minerhub.txt`：

```ini
# 面板地址（矿机能访问到的地址，不要带安全入口后缀）
SERVER=http://192.168.1.10:8800
# 面板【设置】页里的 Farm Key
FARM_KEY=你的FarmKey
# 矿机名：留空 = rig-网卡MAC后6位
RIG_NAME=
# SSH / 控制台登录密码，请改掉默认值
PASSWORD=minerhub
# 留空 = DHCP 自动获取 IP（推荐）
STATIC_IP=
```

> 注意：注释必须单独写一行，不要写在值的后面。

**4）插到矿机上开机**

在 BIOS 里选择从 U 盘启动。大约 1 分钟后，矿机会出现在面板的【矿机】列表里。

> 💡 同一份配置可以刻任意多根 U 盘，矿机名按网卡 MAC 自动生成，不会重名。
> ⚠️ 矿机**换了主板**后网卡 MAC 会变，矿机会以新名字上线。建议给每台矿机填好 `RIG_NAME=`，换主板后名字就不会变。

**BIOS 建议设置：**

- 关闭 Secure Boot；启动顺序把 U 盘排第一。
- 多卡主板务必打开 **Above 4G Decoding**；如果识别不全或开机卡住，把 PCIe 速率设为 **Gen1 / Gen2**。
- **Restore on AC Power Loss = Power On**：停电恢复后自动开机。
- 要用定时开机：打开 **Wake on RTC / Resume by RTC Alarm**（设为 By OS）和 **Wake on LAN**。

### 方式 B：在已有 Ubuntu 上安装 Agent

前提：Ubuntu Server 22.04 / 24.04，NVIDIA 驱动已经装好（`nvidia-smi` 能正常输出）。没装驱动的话先执行：`sudo ubuntu-drivers install && sudo reboot`。

到面板【设置】页复制安装命令，在每台矿机上执行。末尾的矿机名可以省略：

```bash
curl -fsSL http://面板地址:8800/dl/install-agent.sh | sudo bash -s -- http://面板地址:8800 <FARM_KEY> rig-01
```

脚本会依次：安装依赖 → 下载最新版 SRBMiner → 安装 Agent → 注册开机自启 → 禁止休眠并开启 sysrq。几秒后矿机就会出现在面板里。

升级 SRBMiner：在同一条命令前加 `SRB_UPDATE=1`。

## 第三步：开始挖矿

1. **建飞行表**：【飞行表 → 新建飞行表】，点一个快速模板，填上**钱包地址**后保存。
2. **建超频**（可选）：【超频 → 新建超频】，按显卡型号填写，见下面的超频说明。
3. **分配**：在矿机卡片上点【详情 → 配置】，选好飞行表和超频方案。面板会预览最终的矿工启动命令。
4. 点【启动挖矿】。大约 10 秒后，就能看到每张卡的算力。

## 功能使用教程

网页右上角和登录页可切换浅色 / 深色模式，选择会保存在当前浏览器；首次访问跟随系统主题。手机端使用紧凑页头、分行指标和触控按钮，点击「展开显卡明细」查看每张卡的数据。

### PRL 临时钱包（1.1.0）

> 本钱包仅建议临时存放 PRL，请及时转出，不建议长期存放。

**1.1.1 修复钱包页“服务器处理请求失败”：** 启用 `ProtectSystem=strict` 的部署需要额外允许钱包存储目录写入。拉取代码后重新运行 `sudo bash server/install-server.sh`，脚本会按现有服务用户创建 0700 的 `wallet-data/` 和 `wallet-secrets/`，通过独立的 `30-wallet-storage.conf` 仅开放这两个目录，保留已有服务隔离配置。新钱包主密钥存入 `wallet-secrets/wallet.key`；已有根目录 `wallet.key` 继续使用，不移动、不替换。使用自定义钱包路径时，请自行为对应目录配置服务用户权限与 `ReadWritePaths`。

**1.1.2 手续费与同步显示：** 默认选择快速／标准／经济三档，使用与官方桌面客户端相同的 Blockbook 报价，目标分别为约 1／10／25 个区块；网络拥堵会影响实际确认时间。显示的是每 1 KB 的价格，实际总手续费按交易大小计算。报价仅查询目标区块数，不发送钱包地址、金额或助记词；使用 HTTPS 并缓存 60 秒。报价获取失败或过期时会明确提示，可在高级选项中自行填写费率。同步页展示节点数、网络高度及区块头／交易筛选数据／钱包扫描三阶段进度；没有节点或目标高度时显示等待状态，不虚构百分比。

1. 拉取代码后重新运行 `sudo bash server/install-server.sh`。安装脚本安装 Python 依赖，并下载固定版本 **Oyster v1.5.8**，核对内置 SHA-256 后安装；安装本身不会创建钱包或转账。已有自定义端口会保留，也可显式传入端口。
2. 配置 HTTPS 域名及【设置 → 面板对外地址】，绑定登录 Passkey，然后打开【PRL 钱包】创建或导入钱包。生成 24 个英文 BIP39 单词，支持导入有效的 12 / 15 / 18 / 21 / 24 词英文助记词；兼容官方 Oyster 默认账户，不支持额外 BIP39 口令。
3. 核对网络并完成 Passkey 验证。首次签署创建 / 导入操作的 Passkey 获得钱包授权。网络创建后固定；导入从头扫描，余额完整显示和转出需等待同步。
4. 收款页显示当前地址和本地生成的二维码。转账确认固定完整收款地址、精确到 Grain（1e-8 PRL）的金额及 PRL/kB 费率，再进行一次性 Passkey 验证。费率不是固定总手续费，实际手续费另计；提交不等于链上确认。
5. 查看 / 导出助记词每次均需钱包 Passkey。查看 30 秒自动隐藏，离开标签页或关闭弹窗也会隐藏；不会存入浏览器持久存储。导出文件是明文备份，需自行妥善保管。

**钱包授权独立于登录。** 新增登录 Passkey 不自动获得钱包权限，须由已有钱包 Passkey 授权。撤销钱包授权也需已有钱包 Passkey，至少保留一个；仍具钱包授权的凭据不能直接从登录设置删除。设备全部丢失或更换域名时，可先绑定新登录 Passkey，再使用离线助记词及新 Passkey 恢复钱包授权，原授权名单撤销，钱包与余额保留。`passkeys-reset` 仅重置登录凭据，不会解密、删除钱包或授予新钱包权限。

**异常结果不会自动重发。** 转账操作和状态持久化；如果 RPC 超时或进程中断导致结果不明确，禁止继续转出。刷新时仅在发现唯一匹配的本钱包转出记录后解除锁定。无法核实的情况不会猜测失败；请通过交易记录核实，必要时用离线助记词在官方钱包恢复，避免重复付款。

**存储与运行：** 助记词、钱包口令、钱包授权名单及操作内容用 AES-256-GCM 加密，主密钥不放入面板 SQLite。Oyster 为独立子进程，使用 SPV 模式和本机 TLS RPC，校验其证书；默认端口 54427 仅绑定 `127.0.0.1`，无需向公网开放。签名临时解锁 30 秒，操作后立即锁定；锁定失败会停止受管签名进程。Passkey 是操作授权，服务器和加密主密钥仍属于热钱包信任边界。

**备份：** 优先通过钱包 Passkey 离线备份助记词；完整实例恢复还需安全备份 `wallet-data/`、独立的 `wallet.key` 及面板 `data/`。复制运行中的 SQLite 文件并不构成一致性备份，完整目录备份请先停止面板服务。丢失主密钥不能用登录密码解密钱包数据；导出的离线助记词可在官方钱包恢复。不要把钱包目录或主密钥提交到 Git、上传公开备份或放进普通面板下载目录。

可选环境变量：`MINERHUB_WALLET_DIR`、`MINERHUB_WALLET_KEY_FILE`、`MINERHUB_OYSTER`、`MINERHUB_WALLET_PORT`。手动部署需安装 `server/requirements.txt` 并执行 `python server/install-wallet.py server/bin/oyster`；`MINERHUB_SKIP_OYSTER=1` 可只安装面板，钱包创建功能会保持不可用。官方接口参考 [Oyster JSON-RPC](https://github.com/pearl-research-labs/pearl/blob/v1.5.8/wallet/docs/user/json-rpc.md)。

### 阈值自动转出（1.2.0）

【PRL 钱包 → 自动转出】填写阈值、目标地址和快速／标准／经济速度，勾选启用并保存。确认页会完整显示地址、阈值、每次金额、当前报价及授权费率上限；使用已有钱包 Passkey 验证后才生效。启用、修改地址、阈值或速度都需要重新验证，普通登录权限不能修改已授权规则。关闭开关或点击【立即关闭】无需 Passkey，停止后续转出；已经提交的链上交易不能撤回。

后台每分钟检查一次**已确认可用余额**，关闭网页或退出登录后仍继续执行。每次只转出阈值金额，不是转走全部余额。例如阈值 10 PRL，余额达到 10 PRL 且额外足够预留手续费时，每次自动转出 10 PRL；余额恰好 10 PRL 时等待手续费余额。另按所选速度的有效 1 KB 报价预留手续费余额，实际费用由 Oyster 根据交易大小计算并额外扣除。大量小额输入可能使真实交易超过 1 KB。

规则使用网络动态报价，但不超过**授权时该档报价的 3 倍**；超过上限、报价失效、断网或未同步时等待。上一笔自动转账至少确认一次后才判断下一笔；任何手动或自动转账结果不明确时暂停，不会自动重发。操作和待核实状态持久化，重启不会丢失；后台会自行核对唯一匹配的交易，无需保持页面打开。【面板转出记录】区分自动与手动。恢复钱包授权或撤销批准此规则的设备会关闭自动转出，需重新验证后启用。

规则、阈值、目标、批准设备和运行状态加密保存在独立钱包数据库，复用原有钱包备份。只支持当前 PRL 链的普通地址；使用交易所地址前确认充值网络和最低充值额。此功能不支持 Memo / Tag，不要用于要求附言的充值地址。默认关闭；安装或升级不会自行启用任何自动转出规则。

### 矿场趋势

【矿机】页顶部显示所有矿机的总算力和总 GPU 功耗曲线，可切换 6 小时、24 小时、3 天、7 天，鼠标移到曲线数据点可查看时间和数值。使用不同算法的矿机按算法分别汇总算力；功耗始终汇总所有矿机。

曲线读取已有历史记录，不需要升级 Agent。功耗为显卡读数之和，不含主板、CPU 和电源损耗；无上报数据的时段显示断点。

### 飞行表（挖什么、去哪挖）

| 字段 | 说明 |
|---|---|
| 算法 | `quantus` 或 `pearlhash`（也可以填 SRBMiner 支持的其它算法） |
| 矿池 | `host:port` |
| 钱包 | 你的钱包地址；可写 `钱包地址.%RIG%`，`%RIG%` 会替换为矿机名 |
| 矿工名 | 默认 `%RIG%`；如果矿池要求把矿工名写在钱包后面，这里就留空 |
| TLS | 矿池要求 SSL 端口时勾选 |
| 额外参数 | 原样追加到矿工命令行，例如 `--gpu-intensity 30` |
| 矿工程序 | SRBMiner-MULTI / LDMiner / WildRig Multi |

**用 WildRig 挖 Pearl**：矿工程序选 WildRig，矿池 `pool.pearlhash.xyz:9000`（TLS 用 `hk.pearlhash.net:9443` 并勾选 TLS），钱包填 PRL 地址；要同时领合并挖矿的 NOCK，钱包写成 `PRL地址@nock=NOCK地址`。
WildRig 的锁核心 / 锁显存 / 功耗墙由 Agent 在启动前用 `nvidia-smi` 设置，核心偏移、显存偏移、风扇由 WildRig 写入。程序默认装在 `/opt/minerhub/wildrig/`，删除该目录即可在下次启动时自动更新；在 `agent.json` 里写 `"wildrig_version": "0.51.8"` 可固定版本。

### 超频

- **一个数字**：整台矿机所有卡都用这个值。
- **多个数字**（空格或逗号分隔）：按 PCI 插槽顺序逐卡设置，例如 `1680 1560 1560 1560`（GPU0 是 3060，其余是 3060 Ti）。数量不够时，用最后一个值补齐。
- 留空 = 不设置该项。
- Linux 下推荐用「**锁频 + 功耗墙**」，比偏移量更稳定。勾选「启动矿工时先重置为默认值」可以避免上一次的设置残留。
- 修改后不用手动重启，矿工会自动重启并应用新设置。

参考值（RTX 30 系挖 Pearl，仅供参考，请以自己矿机稳定为准）：

| 显卡 | 核心锁频 | 显存锁频 | 功耗墙 |
|---|---|---|---|
| RTX 3060 | 1680 | 5001 | 不设置 |
| RTX 3060 Ti | 1560 | 5001 | 不设置 |
| RTX 3070 | 1560 | 5001 | 不设置 |

### 定时任务

- 点「**模板：白天挖矿（开机 + 关机）**」，一键生成每天定时开机和关机的任务。适合按峰谷电价挖矿或白天用太阳能发电挖矿。
- 支持的动作：开机、关机、启动挖矿、停止挖矿、重启矿工、重启系统；可以选择全部矿机或单台矿机，以及每周哪几天执行。
- **定时开机原理**：机器关机后 Agent 不在运行，所以靠两层保障。① 关机前，Agent 把下次开机时间写入主板的 RTC 闹钟，断网也能生效。② 到点时，面板再让同一局域网里另一台在线矿机发送 WOL 唤醒包兜底。需要在 BIOS 里打开 RTC 唤醒和 WOL。
- 时区在【设置】里修改，定时任务按这个时区执行。

### 看门狗与保护（【设置】页）

| 设置 | 作用 |
|---|---|
| 超温停机 °C / 恢复温度 °C | 任一张卡超过停机温度就暂停挖矿，降到恢复温度后自动继续 |
| 零算力 N 分钟重启矿工 | 矿工卡死或算力为 0 时自动重启矿工 |
| 1 小时内重启矿工 N 次后重启系统 | 重启矿工无效时升级为重启系统（每天最多 3 次） |
| 掉卡检测 | 某张卡 5 分钟没有算力就告警（Telegram 可推送） |

### Telegram 通知与机器人

1. 在 Telegram 里找 **@BotFather**，发送 `/newbot`，拿到 Bot Token。
2. 打开你的机器人点 **Start**（也可以把它拉进群里，在群里发 `/start`）。
3. 面板【设置 → Telegram】填入 Bot Token，点「获取 Chat ID」，然后保存，再点「发送测试」。
4. 勾选需要推送的通知类型；如果想用命令控制矿机，打开「允许机器人命令」。

| 命令 | 作用 |
|---|---|
| `/status` | 矿场总览 |
| `/rig 矿机名` | 单台矿机详情 |
| `/report` | 立即发送日报 |
| `/mine` `/stop` `/restart` | 启动挖矿 / 停止挖矿 / 重启矿工 |
| `/reboot` `/shutdown` | 重启系统 / 关机（需要二次确认） |
| `/wake 矿机名 或 all` | 网络唤醒 |
| `/mute 小时` `/unmute` | 告警静音 / 取消静音 |

机器人只响应你填写的那个 Chat ID。服务器访问不了 Telegram 时，可以在「API 地址」里填反代地址。

### MinerHubX OS 常用命令（SSH 登录用户名 `miner`）

| 命令 | 作用 |
|---|---|
| `mh status` | 矿机名、IP、面板地址、Agent / 矿工状态、各卡温度和功耗 |
| `mh log` | 实时查看矿工日志 |
| `mh agent` | 查看 Agent 日志 |
| `mh config` | 编辑 U 盘上的配置并立即应用 |
| `mh update` | 从面板下载最新版 Agent 并重启 |
| `mh update-srb [URL]` | 升级 SRBMiner |

## 安全建议

**1.0.4 Passkey：**先将面板配置为固定的 HTTPS 域名，并在【设置 → 基础 → 面板对外地址】保存该地址。然后在【设置 → Passkey 通行密钥】输入当前密码、填写设备名称并添加，按设备提示完成指纹、面容或 PIN 验证。之后可在登录页选择【使用 Passkey 登录】，同样支持保持登录 30 天。可以绑定多个设备、查看最近使用时间，移除时需再次确认当前密码，其他设备的会话会撤销。Passkey 登录不额外要求图形验证码；密码登录仍保留原来的限速与验证码机制。

升级至 1.0.4 请重新运行 `sudo bash server/install-server.sh`（自定义端口请在末尾填写原端口），安装脚本会配置虚拟环境和 `server/requirements.txt` 中的依赖。手动部署则需 Python 3.10+，使用 `python3 -m venv .venv`、`.venv/bin/python -m pip install -r server/requirements.txt` 后，通过 `.venv/bin/python server/server.py` 启动。

Passkey 绑定域名，普通 HTTP / IP 地址不可用；开发环境支持 `http://localhost`。更换域名需要重新绑定。设备丢失可使用管理员密码登录并移除对应凭据；必要时在面板服务器执行 `sudo MINERHUB_DATA=/opt/minerhub-server/data /opt/minerhub-server/venv/bin/python /opt/minerhub-server/server.py passkeys-reset` 移除全部 Passkey 并撤销全部会话。普通改密不删除已绑定的 Passkey。实现参考 [WebAuthn 标准](https://www.w3.org/TR/webauthn-3/) 和 [Duo Labs py_webauthn](https://duo-labs.github.io/py_webauthn/)。

1.0.3 的登录防护：同一 IP 在 10 分钟内连续失败 3 次后要求一次性图形验证码，失败 8 次后限速至窗口结束；全站每分钟最多允许 50 次失败 / 待验证登录，超过 20 次时提前要求验证码。验证码 3 分钟有效且绑定来源 IP。限速记录保存在 SQLite，服务重启不会清零。

默认勾选「保持登录 30 天」；取消后会话最长 24 小时，30 分钟无请求失效。退出会撤销当前会话，改密会撤销全部会话。升级至 1.0.3 后旧会话需要重新登录。修改密码时须提供当前密码，新密码需为 12～128 位；已有密码不会在升级时自动改变。

面板写入接口要求同源 JSON 请求和 `X-MinerHubX-Request: 1` 请求头，退出登录改为 POST。反向代理应覆盖 `X-Real-IP` / `X-Forwarded-For`，并设置 `X-Forwarded-Proto`；公网部署仍需开启 HTTPS。

- **Farm Key 等同于矿机的 root 权限**（可以向矿机下发命令），不要外泄。如果泄露了，到【设置】里更换，再重新给矿机配置。
- 面板请保留**安全入口后缀**，并修改默认管理员密码。
- 放在公网时请使用 HTTPS 反向代理，不要直接暴露 8800 端口。
- 修改 MinerHubX OS 的默认登录密码（`minerhub.txt` 里的 `PASSWORD=`）。
- 不要在公开场合发 Telegram Bot Token。

## 常见问题与排查

**矿机不上线 / 显示离线**
1. 先看【矿机】列表里有没有一台**新名字**的矿机。换主板或网卡后，矿机名会改变（见上文）。
2. 给矿机接上显示器：开机后屏幕会显示矿机名、IP 和面板地址。如果停在 BIOS，就检查启动顺序和多卡相关的 BIOS 设置。
3. SSH 登录后运行：`mh status`、`mh agent`，或 `journalctl -u minerhub-agent -n 50`。

**显卡识别不全 / 掉卡**
运行 `nvidia-smi` 看看识别到几张卡。识别不全通常是转接卡、延长线或供电的问题。可以先少插几张卡开机，再逐张加上去，找出有问题的那一张。

**单卡算力显示为 “—”**
在【详情 → 矿工日志】里展开「SRBMiner API 原始 JSON」，确认矿工 API 是否正常输出。

**日志位置**

```bash
journalctl -u minerhub-agent -f          # 矿机 Agent 日志
tail -f /var/log/minerhub/miner.log      # 矿工日志
journalctl -u minerhub-server -f         # 面板日志
```

## 目录结构

```
MinerHubX/
├── server/                   面板（上传到面板服务器）
│   ├── server.py             后端：API、定时任务、看门狗策略、Telegram
│   ├── install-server.sh     一键安装（/opt/minerhub-server + systemd）
│   └── static/
│       ├── index.html        面板网页（单文件，支持手机）
│       └── dl/               矿机从面板自动下载的文件
│           ├── agent.py          矿机端 Agent
│           └── install-agent.sh  矿机一键安装脚本
├── os/                       MinerHubX OS 镜像构建
│   ├── build-image.sh        构建脚本（输出 os/out/*.img.xz）
│   ├── config-partition/     U 盘 MINERHUB 配置分区模板（minerhub.txt）
│   └── rootfs/               打进系统的文件（开机配置、systemd 服务、mh 工具）
└── docs/images/              截图
```

## 许可证与免责声明

本项目基于 [MIT License](LICENSE) 开源。

- MinerHubX 本身**不包含任何挖矿程序**。SRBMiner-MULTI 由其作者另行发布，在安装时从官方 GitHub 下载，并按其规则收取开发者费用。
- 挖矿有电费、硬件损耗和币价波动等风险，超频可能导致系统不稳定。请根据当地法律法规和自身情况决定是否挖矿，风险自负。

---

<div align="center">

如果这个项目对你有帮助，欢迎点个 ⭐ Star，也欢迎关注原作者：

📝 博客：**[零度博客 freedidi.com](https://www.freedidi.com)** · 📺 YouTube：**[零度解说 @lingdujieshuo](https://www.youtube.com/@lingdujieshuo)**

</div>
