# Windows Agent 本地验证

验证日期：2026-12-04。Agent 版本：`1.2.0-windows.1`。

## 已验证

- Windows x64 独立 EXE 构建成功，`CGO_ENABLED=0`，不依赖 WSL、Python 或 .NET。
- 本机 `--check` 识别 RTX 3070 Ti Laptop GPU、NVIDIA 驱动 610.62，读取 GPU 温度、功耗、显存与系统内存、磁盘及网卡信息。未联系生产后台或启动真实矿工。
- Go 自动化测试使用真实 MinerHubX Python 后台、隔离 SQLite 数据库与模拟 NVIDIA/矿工子进程。覆盖飞行表启停、算力与份额上报、日志读取、PowerShell 往返、回执失败重试且不重复执行、后台中断持续运行、agent 重启后离线恢复缓存配置。
- 单元测试覆盖参数转义、逐卡超频参数、PCI 总线映射、WildRig 日志解析、Farm Key 请求头、拒绝跟随 HTTP 重定向、身份隔离、指令中断恢复、温度保护与本地控制开关。
- Windows Job Object 测试确认超时终止进程及其子进程；Windows 服务处理器测试确认启动、状态查询和停止流程；单实例锁测试通过。
- `go vet ./...`、PowerShell 脚本语法解析、Windows 面板交互测试、既有矿场历史曲线测试与钱包界面测试通过。

## 验证边界

- 未连接或升级生产服务器。
- 当前开发进程未提升管理员权限；Windows 服务注册/卸载脚本已完成语法检查，服务处理器已自动化测试，未在本机 SCM 中实际注册服务。
- 未执行真实挖矿、超频、系统重启或关机。第三方 Windows 矿工、具体 GPU/驱动的超频支持，以及 BIOS/网卡 WOL，仍需在目标矿机确认。
- Windows 不提供本项目 Linux agent 所用的 RTC 定时开机功能；Windows agent 支持 WOL 中继并上报该能力限制。

复现命令与安装方式见 [Windows Agent 文档](../windows-agent/README.md)。
