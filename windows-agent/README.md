# MinerHubX Windows Agent

原生 Windows x64 独立 EXE，使用 Win32 服务管理器与 Job Object，直接接入现有 MinerHubX 后台。无需 WSL、Python 或 .NET。支持 Windows 10 / 11 x64、Windows Server 2016+；GPU 监控需要 NVIDIA 驱动与 `nvidia-smi.exe`。

## 安装

1. 解压 `minerhub-agent-windows-amd64.zip`。
2. 安装 NVIDIA 驱动，运行 `nvidia-smi` 确认识别显卡。
3. 从矿工作者获取 **Windows 版** SRBMiner-MULTI、WildRig Multi 或兼容的 LDMiner，将完整目录（包含 DLL 和其他依赖）放到下述路径，或通过安装参数指定现有路径。本包不包含第三方矿工，也不会下载或执行面板上的 Linux 二进制。
4. 在解压目录打开**管理员 PowerShell**，执行：

```powershell
.\install.ps1 -Server 'https://miner.example.com' -FarmKey 'YOUR_FARM_KEY' -Rig 'win-rig-01'
```

`Server` 是面板根地址，不附加登录安全入口后缀。无需给 Windows 开入站端口。若系统阻止运行刚下载的脚本，检查包来源后，先对解压后的文件执行 `Unblock-File`；也可以仅对本次进程使用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 ...`，不必修改系统执行策略。

默认安装目录：`C:\ProgramData\MinerHubX`，服务名：`MinerHubXAgent`，延迟自动启动，异常退出自动重启。新矿机首次接入为停止状态，需在后台分配飞行表并启动挖矿。

默认矿工路径：

| 飞行表矿工 | Windows 可执行文件 |
|---|---|
| SRBMiner-MULTI | `C:\ProgramData\MinerHubX\miners\srbminer\SRBMiner-MULTI.exe` |
| WildRig Multi | `C:\ProgramData\MinerHubX\miners\wildrig\wildrig-multi.exe` |
| LDMiner | `C:\ProgramData\MinerHubX\miners\ldminer\ldminer.exe` |

指定现有矿工示例：

```powershell
.\install.ps1 -Server 'https://miner.example.com' -FarmKey 'YOUR_FARM_KEY' -Rig 'win-01' -MinerPath 'D:\Miners\SRBMiner\SRBMiner-MULTI.exe'
```

服务默认使用 LocalSystem。安装目录只允许 SYSTEM 和管理员修改；外部矿工目录也必须只允许可信管理员写入。Farm Key 具有远程控制权限，勿公开。远程终端使用 Windows PowerShell 5.1，以服务账号执行；可在安装时使用 `-DisableShell` / `-DisablePower`，或在配置中关闭相应功能。

## 配置、日志与管理

配置文件为安装目录下的 `agent.json`，格式见 `agent.example.json`。相对矿工路径以配置文件目录为基准；可通过 `nvidia_smi` 指定 `nvidia-smi.exe` 的绝对路径。默认每 10 秒上报，允许的间隔为 2–30 秒；矿工 API 默认使用本机 `127.0.0.1:21550`。保持 API 端口不被其他矿工占用，勿将矿工 API 暴露到公网。

```powershell
$agent = 'C:\ProgramData\MinerHubX\minerhub-agent.exe'
& $agent --version
& $agent --check                   # 只校验本机配置并显示硬件，不联系后台或启动矿工
& $agent --service status
& $agent --service stop
& $agent --service start
Get-Content 'C:\ProgramData\MinerHubX\logs\agent.log' -Tail 60 -Wait
```

前台排查：先停止服务，再运行 `& $agent --config 'C:\ProgramData\MinerHubX\agent.json'`，按 Ctrl+C 退出。服务与前台实例不能同时使用同一配置目录。修改配置后重启服务。

`logs\agent.log` 为 Agent 日志，`logs\miner.log` 为矿工日志，保留一个轮转备份。`state.json` 缓存后台配置、指令执行记录和每日看门狗重启次数；断网时继续使用缓存飞行表。配置损坏时会退出并报告错误，不会静默清空配置。切换服务器、Farm Key 或矿机名后，不会沿用上一身份的缓存。

## 兼容范围

| 功能 | 行为 |
|---|---|
| 鉴权和上报 | 使用现有 `X-Farm-Key`、`POST /api/agent/report` 与 `/api/agent/ack`；原后台即可接入，无需迁移数据库 |
| GPU 和系统监控 | NVIDIA 温度、风扇、功率、频率、利用率、显存、PCI 总线、系统内存、磁盘、网卡与运行时间；驱动不提供的数值上报为空 |
| 飞行表 | 对齐 Linux agent 的 SRBMiner / LDMiner 参数；WildRig 支持独立参数；替换 `%RIG%`，配置变化后自动重启 |
| 算力与份额 | 解析 SRBMiner 兼容 API、WildRig API 与最近统计日志，按 PCI 总线匹配混卡算力 |
| 进程管理 | 独立 Job Object 拥有矿工及其子进程；停止服务或 agent 异常退出时一并清理；不会按进程名杀掉用户自行运行的其他矿工 |
| 远程运维 | 重启矿工、读取日志、PowerShell 命令与回执、Windows 重启/关机、WOL 中继 |
| 看门狗 | 超温暂停、降温恢复、崩溃退避重启、零算力重启、掉卡告警；后台允许且本地允许时可自动重启系统，每日本地持久化限制 3 次 |
| 超频 | SRBMiner / WildRig 参数和 `nvidia-smi` 锁频/功耗命令；Windows 驱动、WDDM/TCC 模式及矿工版本会影响支持范围，失败会记录日志 |
| 定时开机 | **不支持 Linux `rtcwake`**。Windows 关机后的定时开机依赖另一台在线矿机发 WOL、网卡与 BIOS 设置；后台 Windows 关机窗口会说明此限制 |

矿工均需使用对应 Windows 版，并与当前飞行表参数/API 兼容；本地自动测试使用模拟矿工，不代表对每个第三方矿工版本或每张显卡的超频进行了实测。先在一台矿机上验证参数和驱动支持，再批量部署。

收到的命令先持久化再执行，回执发送失败会重试。若执行途中 agent 崩溃，会将命令标记为中断并回报失败，避免重复执行可能已有副作用的命令。后台当前在返回心跳前就将命令标记为已发送；若响应在到达 agent 前丢失，原协议不提供重新投递保证，可在面板检查状态后重新下发。

## 升级与卸载

解压新包，使用原地址、Key、矿机名重新执行 `install.ps1`。脚本先停止服务，再替换 EXE，保留其他配置、矿工、日志和状态；旧配置备份到 `agent.json.bak`。若安装在自定义目录，升级时继续使用相同的 `-Destination`。`-NoStart` 可用于只安装而不启动。

在包目录运行管理员 PowerShell：

```powershell
.\uninstall.ps1
```

卸载仅停止并移除服务，保留所有文件；自定义安装目录需传 `-Destination`。不需要矿机继续运行时，先在面板停止挖矿。

## 从源码构建与本地验证

需要 Go 1.26+。Windows PowerShell：

```powershell
cd windows-agent
go test ./...
go vet ./...
.\build.ps1 -CopyToServer
```

生成 `dist\minerhub-agent-windows-amd64.zip` 和 SHA-256 校验文件。`-CopyToServer` 同时复制到 `server\static\dl\windows-agent.zip`，将该文件随服务器升级部署后，面板【设置】会显示下载入口；未部署安装包时显示“尚未上传”。Go 构建产物不提交到 Git。GitHub Actions 的 Windows agent 工作流也会生成可下载构建产物。

Linux 构建机可执行：`GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o minerhub-agent.exe .`，再将 EXE 与安装脚本、示例配置及本说明一起压缩。

完整联调需要 Python 3.10+，运行真实后台并使用隔离数据库和模拟 NVIDIA/矿工进程，不启动真实挖矿、不重启或关闭测试电脑：

```powershell
$env:MINERHUB_TEST_PYTHON = (Get-Command python).Source
go test -v -count=1 ./...
```

覆盖认证、上报、飞行表启停、算力/份额、日志、PowerShell 回执、后台断连、温度保护、指令恢复、进程超时及单实例。`tests/windows_agent_backend.py` 是仅用于本地测试的后台入口，不得部署。
