# MinerHubX

自托管的 NVIDIA 矿机管理面板，集成矿场监控、远程运维和 PRL 临时钱包。

**当前版本：1.3.2** · [English](README.md) · [MIT License](LICENSE)

面板部署在自己的 Linux 主机或 VPS 上，矿机通过 Agent 主动连接。浏览器和手机均可管理，支持浅色、深色模式；无需 Docker 或独立数据库服务。

![MinerHubX 英文深色矿场总览](docs/images/farm-overview-en.jpg)

*1.3.2 实际界面，使用本地演示数据；不含真实矿场、密钥或钱包信息。*

### 从一张显卡到整个矿场

- **集中查看**：算力和功耗趋势、逐卡温度、风扇、份额和在线状态。
- **找到表现异常的卡**：全矿场 GPU 排名，按算力、名称、功耗和能效排序。
- **统一管理 Linux 与 Windows**：原生 Agent、飞行表、逐卡超频、批量操作和定时任务。
- **用熟悉的语言管理**：English（默认）、中文、Русский，搭配深色、浅色和手机界面。
- **按需启用 PRL 临时钱包**：Passkey 授权敏感操作，支持三档费率与阈值自动转出。只建议临时存放 PRL，请及时转出。

<details>
<summary>查看 GPU 列表的浅色界面</summary>

![MinerHubX GPU 排名与筛选](docs/images/gpu-list-en.jpg)

</details>

## 目录

- [功能与支持范围](#功能与支持范围)
- [快速部署](#快速部署)
- [矿机接入与开始挖矿](#矿机接入与开始挖矿)
- [PRL 临时钱包](#prl-临时钱包)
- [自动转出](#自动转出)
- [日常管理](#日常管理)
- [升级与维护](#升级与维护)
- [数据与备份](#数据与备份)
- [常见问题](#常见问题)
- [项目结构](#项目结构)
- [许可证与致谢](#许可证与致谢)

## 功能与支持范围

| 模块 | 当前功能 |
|---|---|
| 界面语言 | 英语（默认）、中文、俄语；登录页和页头切换，记住当前浏览器的选择 |
| 矿场监控 | 在线状态、整机与单卡算力、温度、风扇、GPU 功耗、频率、份额、矿工运行时间 |
| GPU 列表 | 汇总全矿场显卡，按算力、名称、功耗或能效升降序排名；支持搜索及算法、在线状态筛选 |
| 历史曲线 | 矿场总算力和总 GPU 功耗，支持 6 小时、24 小时、3 天、7 天；不同算法的算力分别汇总 |
| 飞行表 | 管理算法、矿池、钱包和启动参数，分配到矿机；支持 SRBMiner-MULTI、LDMiner、WildRig Multi |
| 超频与运维 | 超频方案、逐卡参数、批量启停、重启矿工、重启系统、关机、日志和远程终端 |
| 调度与保护 | 定时任务、RTC / WOL 唤醒、矿工守护、零算力恢复、超温停机与降温恢复 |
| 通知 | 事件记录、Telegram 告警、日报与机器人命令 |
| 登录与授权 | 密码登录、失败限速、按需验证码、30 天保持登录、Passkey 登录及独立钱包授权 |
| PRL 钱包 | 创建 / 导入、余额、同步进度、收款二维码、三档手续费、手动转出、助记词查看 / 导出 |
| 自动转出 | 按阈值向固定地址转出，规则需 Passkey 授权，支持立即关闭、费率保护和异常暂停 |

### 运行环境

| 组件 | 运行环境 |
|---|---|
| 面板 | 使用 systemd 的 Ubuntu / Debian，Python 3.10+；安装脚本配置独立虚拟环境和依赖 |
| 矿机 Agent | 面向原生 Ubuntu 22.04 / 24.04、x86_64、NVIDIA 显卡；需可正常运行 `nvidia-smi` |
| Windows Agent | Windows 10 / 11 x64、Windows Server 2016+；独立 EXE 与 Windows 服务，需 NVIDIA 驱动和 Windows 版矿工 |
| MinerHubX OS | 基于 Ubuntu Server 24.04 的可构建矿机镜像，支持 Legacy BIOS / UEFI |
| 钱包后端 | 官方 Oyster v1.5.8，安装时校验固定 SHA-256；自动下载支持 Linux amd64 / arm64 |

Windows 原生 Agent 的安装、构建和兼容范围见 [Windows Agent 文档](windows-agent/README.md)。Windows 定时开机依赖 WOL，不支持 Linux RTC 闹钟；WSL 未作为完整支持的矿机环境。超频、风扇控制、RTC / WOL 等功能还取决于显卡、驱动、主板和网络条件。

功耗曲线显示**显卡功耗之和**，不包含主板、CPU 和电源损耗，不代表插座测得的整机功耗。历史记录每分钟采样，保留 7 天；无上报数据时显示断点。

## 快速部署

### 1. 安装面板

在面板服务器执行：

```bash
git clone https://github.com/Terry577/MinerHubX.git
cd MinerHubX
sudo bash server/install-server.sh
```

默认端口为 `8800`。首次安装会生成管理员密码、安全入口后缀，并输出访问地址和矿机接入信息。保存带后缀的完整地址，登录后修改初始密码。

自定义端口，例如 `9000`：

```bash
sudo bash server/install-server.sh 9000
```

安装脚本会安装面板依赖、配置 `minerhub-server` 服务，并下载 Oyster。**安装不会创建钱包、导入助记词或启用自动转出。** 不需要钱包后端时可跳过下载：

```bash
sudo env MINERHUB_SKIP_OYSTER=1 bash server/install-server.sh
```

### 2. 设置 HTTPS 和访问地址

普通监控可以在局域网访问；**Passkey 与钱包授权需要固定的 HTTPS 域名**，仅本机开发允许 `http://localhost`，不支持用 IP 地址绑定 Passkey。

1. 为面板配置 HTTPS 反向代理，转发到面板端口。
2. 在【设置 → 面板对外地址】填写域名，例如 `https://miner.example.com`，不要附加安全入口后缀。
3. 使用带安全入口后缀的 HTTPS 地址重新访问面板。
4. 公网部署时限制后端端口访问，只通过反向代理提供服务。代理应正确传递协议，并覆盖客户端 IP 相关请求头。

不要公开管理员密码、Farm Key、Telegram Token 或钱包备份。Farm Key 用于矿机鉴权，应按可控制矿机的凭据保管。

## 矿机接入与开始挖矿

### 已有 Ubuntu 矿机

先确认 NVIDIA 驱动及 `nvidia-smi` 正常，再从面板【设置】复制矿机安装命令。示例中的地址和 Key 需要替换为自己的值：

```bash
curl -fsSL https://miner.example.com/dl/install-agent.sh | sudo bash -s -- https://miner.example.com 'YOUR_FARM_KEY' rig-01
```

这里使用**不带安全入口后缀**的面板地址。末尾矿机名可省略，默认使用主机名；多台矿机请使用不同名称。

脚本会安装依赖、下载 SRBMiner-MULTI、配置 Agent 和 systemd 自启，同时禁止 Linux 休眠并开启 sysrq。Agent 默认每 10 秒上报一次数据，不要求矿机拥有公网 IP 或开放入站端口。

### 已有 Windows 矿机

使用 [原生 Windows Agent](windows-agent/README.md)，解压安装包后在管理员 PowerShell 执行：

```powershell
.\install.ps1 -Server 'https://miner.example.com' -FarmKey 'YOUR_FARM_KEY' -Rig 'win-rig-01'
```

Agent 为独立 EXE，支持 Windows 服务和同一后台的飞行表、监控及远程 PowerShell。需安装 NVIDIA 驱动以及 Windows 版矿工。构建安装包并上传服务器后，【设置】提供下载入口；详细路径、升级和限制见上述文档。

### 使用 MinerHubX OS

仓库提供镜像构建脚本，镜像需要自行构建。在 Ubuntu 22.04 / 24.04 x86_64 构建主机上，从项目根目录执行：

```bash
sudo env SERVER='https://miner.example.com' FARM_KEY='YOUR_FARM_KEY' bash os/build-image.sh
```

将 `os/out/` 中的 `.img.xz` 镜像写入 U 盘，再编辑 `MINERHUB` 分区内的 `minerhub.txt`，核对面板地址、Farm Key、矿机名和登录密码。插入矿机启动后，在面板分配飞行表。

镜像集成 NVIDIA 驱动、SRBMiner-MULTI 和 Agent。构建参数、启动方式和 USB 配置见 [MinerHubX OS 文档](os/README.md)。

### 配置挖矿

1. 在【飞行表】选择矿工程序，填写算法、矿池和钱包地址。`%RIG%` 会替换为矿机名。
2. 按需要创建超频方案；单个数值应用到全部显卡，空格或逗号分隔的多个数值用于逐卡设置。
3. 打开矿机【详情 → 配置】，分配飞行表与超频方案，核对启动命令后启动挖矿。
4. 在矿机详情检查算力、份额和日志，再按实际稳定性调整参数。

SRBMiner 默认由安装脚本下载；WildRig 在选用时由 Agent 下载。使用 LDMiner 前，需自行将兼容的 Linux 可执行文件放到面板服务器的 `/opt/minerhub-server/static/dl/ldminer`，供 Agent 下载。矿工支持的算法、硬件要求和开发费以各矿工项目为准。

## PRL 临时钱包

> **仅建议临时存放 PRL，请及时转出，不建议长期存放。** 这是由面板服务器保管加密钱包材料的热钱包，Passkey 用于授权操作，不代表服务器不持有密钥。

### 创建与授权

1. 配好 HTTPS 域名，在【设置 → Passkey 通行密钥】绑定登录 Passkey。
2. 打开【PRL 钱包】，选择主网 / 测试网，创建或导入钱包并验证 Passkey。
3. 首次批准创建 / 导入的 Passkey 获得钱包授权。**新增登录 Passkey 不会自动获得钱包权限**，后续设备须由已有钱包 Passkey 授权。
4. 查看并离线备份助记词，等待钱包同步完成后使用转出功能。

新钱包生成 24 个英文 BIP39 单词；支持导入有效的 12 / 15 / 18 / 21 / 24 词英文助记词，兼容 Oyster 默认账户，不支持额外 BIP39 口令。钱包创建后不能在页面切换网络或覆盖现有钱包。

查看 / 导出助记词、手动转账和钱包授权设备变更均需重新验证钱包 Passkey。助记词查看 30 秒后隐藏，关闭弹窗、切换页面或离开浏览器标签页也会隐藏；导出文件是**明文备份**，需自行保管。

### 同步与收款

Oyster 以 SPV 模式运行，无需另行部署完整节点，但需要连接 PRL 网络。同步页显示已连接节点数、网络高度及三个阶段：区块头、交易筛选数据、钱包交易扫描。进度条表示当前阶段；没有节点或尚未取得目标高度时显示等待状态，不虚构百分比。同步未完成时，余额可能不完整。

收款页提供完整地址和本地生成的二维码，请核对网络。导入旧钱包会从头扫描，首次同步可能较久。

### 手续费与手动转出

| 速度 | 网络估算目标 |
|---|---|
| 快速 | 约 1 个区块 |
| 标准 | 约 10 个区块 |
| 经济 | 约 25 个区块 |

报价来自与官方桌面钱包同源的 Blockbook 接口，通过 HTTPS 获取并缓存 60 秒。查询仅发送目标区块数，不发送地址、金额或助记词。高级选项支持自定义费率。

**费率是每 1 KB 交易数据的价格，不是本笔总手续费。** 实际手续费按交易大小计算，额外从余额扣除；区块目标也不是到账时间保证。确认页固定完整目标地址、金额与费率，验证 Passkey 后提交。

结果不明确时，不会自动重发。请先核对【链上交易记录】及【面板转出记录】，不要因超时重复付款。

### 授权设备恢复

设备丢失或更换域名时，先用管理员密码登录并绑定新的登录 Passkey，再用**本钱包的离线助记词 + 新 Passkey**恢复钱包授权。原钱包授权设备会被撤销，钱包与余额保留，自动转出关闭。

仍有钱包权限的 Passkey 不能直接从登录设置删除，应先在钱包页撤销授权；至少保留一个钱包授权设备。

## 自动转出

在【PRL 钱包 → 自动转出】设置开关、触发阈值、目标地址和转账速度，再保存并通过钱包 Passkey 验证。默认关闭。

- **固定金额**：每次转出阈值金额，不是一次转走全部余额。
- **后台运行**：每分钟检查已确认可用余额，关闭网页或退出登录后仍执行。
- **手续费另留**：余额达到阈值后，还需按所选速度额外预留 1 KB 报价的手续费；实际交易可能超过 1 KB，最终费用由 Oyster 计算。
- **确认后继续**：上一笔自动转账至少确认 1 次后，才再次判断是否达到阈值。
- **规则需授权**：开启、修改目标地址、阈值或速度，都需要重新验证 Passkey。关闭开关或点击【立即关闭】无需 Passkey，停止后续转出；已提交的交易不能撤回。

例如阈值为 `10 PRL`：余额恰好 `10 PRL` 时等待手续费余额；达到阈值且满足手续费预留条件后，每次转出 `10 PRL`。若剩余余额仍满足条件，会在上一笔确认后的后续检查中继续执行。

保存规则时会展示并锁定**当时所选档位报价的 3 倍**作为费率上限。报价超过上限、无有效报价、断网或未同步时等待。任何手动或自动转账结果待核实都会暂停后续自动转出；后台只核对唯一匹配的历史交易，不重发不明结果的操作。规则和操作状态加密持久化，重启不会丢失。

恢复钱包授权或撤销批准规则的设备，会关闭自动转出，需重新授权后启用。当前已授权规则和执行情况显示在钱包页，转出记录区分手动与自动。

目标必须是当前 PRL 网络的其他钱包地址。使用交易所地址前核对充值网络和最低充值额；**不支持 Memo / Tag，不要用于要求附言的充值地址**。

## 日常管理

- **语言**：在登录页或页头选择 English、中文、Русский。首次访问默认英语，选择保存在浏览器；切换会刷新页面并保留登录及当前标签页。有未保存表单时会提示，钱包授权进行中不能切换。矿机名称、地址、数值、命令和原始日志保留原文。

- **GPU 列表**：在顶部【GPU 列表】查看所有已上报的显卡，包括离线矿机。点击名称、算力、功耗、能效列标题或使用排序选项切换排名及升降序；手机端使用排序选项。可搜索显卡型号、矿机名称、IP 或 GPU 编号，按算法及在线状态筛选，点击矿机名称打开详情。能效为单卡算力 ÷ 显卡功耗，越高越省电；不同算法需分别比较。离线卡和未上报的指标显示 `—` 并排在末尾，停止挖矿时不使用旧算力参与排名。此功能只需升级面板，无需升级 Agent。
- **主题和手机界面**：登录页及页头可切换浅色 / 深色，选择保存在当前浏览器；手机端可展开显卡明细。
- **超频**：支持核心 / 显存锁频、偏移、功耗和风扇参数；能力取决于矿工、显卡与驱动。不要直接套用其他型号的参数。
- **定时任务**：支持启停挖矿、重启矿工、重启、关机与开机任务，按面板时区执行。RTC 唤醒需主板支持，WOL 需网卡、BIOS 和网络配合；远程 WOL 可由同一局域网内的在线 Agent 代发。
- **看门狗**：在【设置】调整超温、降温恢复、零算力和重复重启策略。后台暂时不可达时，Agent 继续按已有配置管理矿工。
- **Telegram**：配置 Bot Token 与 Chat ID，测试通知后选择事件类型；启用机器人命令后可使用 `/status`、`/rig`、`/report`、`/mine`、`/stop`、`/restart`、`/reboot`、`/shutdown`、`/wake`、`/mute`、`/unmute`。
- **登录**：支持密码或 Passkey。密码登录同一来源在 10 分钟内失败 3 次后要求验证码，并有单来源和全局限速；可选择保持登录 30 天。改密会撤销已有登录会话。

## 升级与维护

### 升级面板

在之前克隆的 **MinerHubX 项目根目录**执行：

```bash
git pull
sudo bash server/install-server.sh
```

安装脚本更新程序和依赖并重启服务，保留数据、密码及现有端口。自定义 systemd drop-in 会继续保留；脚本为钱包创建独立的最小写入目录许可。使用自定义钱包路径时，需要自行设置对应目录权限与 `ReadWritePaths`。

只拉取代码或刷新网页不会更新 `/opt/minerhub-server` 中已安装的程序。已有自动转出规则仍会持续执行，维护前可在钱包页关闭。

### 升级矿机 Agent 与 SRBMiner

面板升级后，在矿机上重新执行【设置】中的接入命令。默认保留已下载的 SRBMiner；强制更新时，将环境变量传给 `sudo` 后的脚本：

```bash
curl -fsSL https://miner.example.com/dl/install-agent.sh | sudo env SRB_UPDATE=1 bash -s -- https://miner.example.com 'YOUR_FARM_KEY' rig-01
```

MinerHubX OS 可使用 `mh update` 更新 Agent，使用 `mh update-srb` 更新 SRBMiner。

### 日志与管理命令

```bash
# 面板服务器
sudo systemctl status minerhub-server
sudo journalctl -u minerhub-server -n 100 --no-pager

# 矿机
sudo journalctl -u minerhub-agent -n 100 --no-pager
sudo tail -n 100 /var/log/minerhub/miner.log

# 查看面板地址和 Farm Key，输出请勿公开
sudo env MINERHUB_DATA=/opt/minerhub-server/data /opt/minerhub-server/venv/bin/python /opt/minerhub-server/server.py info
```

忘记管理员密码可在面板服务器执行，替换为自己的 12～128 位新密码：

```bash
sudo env MINERHUB_DATA=/opt/minerhub-server/data /opt/minerhub-server/venv/bin/python /opt/minerhub-server/server.py passwd 'YOUR_NEW_PASSWORD'
```

`server.py entrance 新后缀` 可修改安全入口；`server.py passkeys-reset` 可重置登录 Passkey 并撤销登录会话。这些命令同样需使用上面的虚拟环境 Python 和 `MINERHUB_DATA`。**重置登录凭据不等于恢复或撤销钱包授权，也不代替关闭自动转出。**

## 数据与备份

默认安装位置：

| 路径 | 内容 |
|---|---|
| `/opt/minerhub-server/` | 面板程序、静态文件和 Python 虚拟环境 |
| `/opt/minerhub-server/data/` | 面板 SQLite 数据，包括矿机配置、登录与权限相关数据 |
| `/opt/minerhub-server/wallet-data/` | 加密钱包数据库、授权规则、执行记录、Oyster 数据与日志 |
| `/opt/minerhub-server/wallet-secrets/wallet.key` | 独立钱包加密主密钥，权限 `0600` |
| `/opt/minerhub-server/bin/oyster` | 安装脚本下载的官方钱包程序 |
| `/opt/minerhub/agent.json` | 矿机端配置，包括面板地址和 Farm Key |
| `/var/log/minerhub/miner.log` | 矿工日志 |

已有根目录 `/opt/minerhub-server/wallet.key` 的部署继续使用原文件，不移动、不替换。设置过 `MINERHUB_WALLET_KEY_FILE` 时，以自定义路径为准。

钱包助记词、口令、授权名单和规则使用 AES-256-GCM 加密，主密钥独立于面板数据库。Oyster 通过仅监听本机的 TLS RPC 工作，默认端口 `54427`，无需向公网开放。Passkey 是操作授权机制，服务器及其加密主密钥仍在热钱包信任范围内。

备份分两种：

1. **离线助记词**：通过钱包 Passkey 导出，妥善离线保管，可用于在兼容的官方钱包恢复资金。
2. **完整实例**：先关闭自动转出并停止 `minerhub-server` 服务，再一致性复制 `data/`、`wallet-data/` 和实际使用的 `wallet.key`；完成后恢复服务。运行中只复制一个 SQLite 文件不能保证完整备份。

丢失加密主密钥后，管理员密码或 Passkey 都不能解密已有钱包数据库。恢复完整实例前请核对其自动转出规则；不要把钱包目录、主密钥或助记词放进 Git、公开下载目录或公开备份。

可选面板环境变量：`MINERHUB_HOST`、`MINERHUB_PORT`、`MINERHUB_DATA`、`MINERHUB_PUBLIC_URL`。钱包可使用 `MINERHUB_WALLET_DIR`、`MINERHUB_WALLET_KEY_FILE`、`MINERHUB_OYSTER`、`MINERHUB_WALLET_PORT` 指定路径与端口，修改后需重启服务。

## 常见问题

| 现象 | 检查方向 |
|---|---|
| 面板返回 404 | 是否使用安装时生成的完整安全入口地址；可用 `server.py info` 查看 |
| 矿机没有上线 | 面板地址是否不带安全后缀、Farm Key 是否匹配、矿机能否访问面板；查看 Agent 日志 |
| 无法绑定 Passkey | 是否使用正确的固定 HTTPS 域名，并与【面板对外地址】一致；普通 HTTP / IP 不支持 |
| 钱包提示存储不可写 | 重新执行面板安装脚本；自定义路径需检查服务用户权限与 systemd 写入许可，不要删除钱包数据 |
| 同步为 0 或等待连接 | 查看节点数和阶段；0 节点表示尚未连上网络，检查 DNS、出站 P2P 连接及钱包日志 |
| 余额少于预期 | 是否完成同步、是否有未确认或尚未成熟的收入、是否选择了正确网络和钱包 |
| 自动转出没有执行 | 查看运行状态：确认余额、手续费预留、网络报价、费率上限、上一笔确认数及待核实记录 |
| 转账超时或结果待核实 | 先核对交易记录；不会自动重发，不要凭超时判断转账失败 |
| 算力、显卡数据异常 | 先检查 `nvidia-smi`、矿工日志及详情中的矿工 API；区分硬件问题与数据采集问题 |

## 项目结构

```text
MinerHubX/
├── server/
│   ├── server.py              面板 API、登录、任务和通知
│   ├── wallet_service.py      钱包管理、授权规则和自动转出
│   ├── install-server.sh      面板安装与升级
│   ├── install-wallet.py      Oyster 下载与校验
│   ├── requirements.txt       面板依赖
│   └── static/
│       ├── index.html         主界面与主题
│       ├── locales.js         英语 / 俄语界面词典，中文使用原始文本
│       ├── i18n.js            语言选择、提示与响应本地化
│       ├── gpus.js            GPU 汇总与排名
│       ├── wallet.js          钱包界面
│       └── dl/                Agent 与矿机安装脚本
├── os/                        MinerHubX OS 构建与配置
├── tests/                     离线检查
└── docs/images/               界面参考图片
```

## 许可证与致谢

MinerHubX 基于零度解说的 [MinerHub](https://github.com/lingdujieshuo/MinerHub) 二次开发，保留原项目版权声明，采用 [MIT License](LICENSE)。

Oyster 和各矿工程序由各自项目维护，遵循各自许可证及使用条款，不属于本项目 MIT 授权范围。挖矿、超频及热钱包使用涉及硬件、费用与资金风险，请自行评估并保管好密钥。
