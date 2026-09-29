# 离线随身翻译 MVP 计划

**网络方案试验（2026-09-29）：** 阶段 1 所用的持久化 `lo0` 服务在重启后导致 `127.0.0.1` 丢失，影响 AnyConnect 和 Clash Verge；现已停用，用户重启后确认 `127.0.0.1` 保留。此前 AP 连通性通过的记录仍是历史事实，不能作为旧方案可安全使用的结论。非回环的 Thunderbolt Bridge 来源候选、保守脚本及恢复步骤见 [NETWORK_LINK_V2.md](NETWORK_LINK_V2.md)；尚未通过真实热点和 Android 验收。

## 目标与边界

Mac 提供无外网的本地 Wi-Fi，并在合盖、屏幕关闭时保持翻译服务可用；Android 只作为 Wi-Fi 客户端，按住录音、松开发送、显示结果。计算和主要供电负担由 Mac 承担。MVP 不包含 BLE、连续监听、TTS、自动语言识别、USB 模式或完整原生 Mac App。

首轮验证目标是 **MacBook Air M5、16 GB、macOS 26.6.2**；M4 Air 作为后续复测目标。以下网络、合盖与功耗结论只对实际测试的机器和系统版本有效，不能由一种机型外推到另一种。

## 阶段与验收门槛

| 阶段 | 实施 | 完成标准 |
| --- | --- | --- |
| 1. 无外网本地网络 | 建立 Mac Wi-Fi AP；Android 手动加入；Mac 启动最小 HTTP/TCP 服务，记录 IP、连接和断线日志 | 开发放行门槛：Android 通过 Mac AP 访问 `/health`，Mac 记录 HTTP 200。8 小时稳定性改为出行前验收。 |
| 2. 合盖与恢复 | 复用 ClamshellKeeper 的限时、电量、thermal 和 watchdog 保护；先完成源码审阅、单测和构建 | 开发放行门槛：上游单测与本机构建通过。短时合盖、到期及异常恢复实机验证改为出行前验收。 |
| 3. 最小通信 | Android 按住录音，松开上传 16 kHz/16-bit/mono PCM；Mac 返回模拟文本；处理超时、断线、重复请求 | 完成一次可靠往返，手机 UI 能显示状态、结果和可理解的错误。先手动连接 Wi-Fi，后加自动网络请求。 |
| 4. 离线推理 | Mac 使用 whisper.cpp Metal 常驻语音识别；中俄等路线默认用 Hy-MT2 7B 本机直译、旅行地点白名单和结果核验，1.8B/Argos 显式备用；Android 双按钮选择说话方，识别原文显示后自动翻译且可编辑重译 | 旧版端到端通信已通过，但 Argos 将「红场」误译为「Красное поле」。7B 同机 24 句对比、10 组回归、真实本地 HTTP 和 Android 构建已通过；目标语言提示词修正了测试中的“火车票”幻觉，日期和航班状态新增复核。新版 Android 热点实机显示与编辑重译仍待验收。 |
| 5. 出行模式 | 电量、温度、最长运行时间、心跳失联保护；测空闲、连接、推理及背包场景 | 无人值守前先通过保护测试；记录 Mac/Android 续航、断线和温度，达到用户实际使用时长。 |

## 阶段 1 实施顺序

1. 记录 macOS、机型、Wi-Fi 接口和当前 Internet Sharing/电源状态，不改设置。
2. 提供一个只监听本地 AP 接口的最小服务，含 `/health` 和请求时间日志。若 AP 接口还不存在，先监听明确指定的接口地址；不默认对所有网络接口开放。
3. 在系统设置中尝试创建本地 AP。macOS Internet Sharing 的官方流程需要选共享来源；无外网的 loopback 来源属于未经官方保证的方案，必须在目标版本实测。任何脚本都应打印变更和清理步骤，不自动改系统网络配置。
4. Android 手动连接，确认拿到 IP，访问 `/health`。分别测试手机关闭移动数据、Mac 断开上游网络、屏幕熄灭后连接是否仍在。
5. 开发阶段以真实 HTTP 200 放行后续通信实现；在出行前于桌面通风环境做 8 小时连接测试，保存时间戳、成功率、断线时长和重连次数。

## 阶段 2 出行前实机验收

1. 先测 Mac 屏幕关闭而盖子打开的状态，记录服务、AP 和系统睡眠日志。
2. 保存原始电源设置；设置有限时长的恢复任务，确认即使测试进程退出也能撤销临时设置。不得只依靠同一进程的 `trap` 清理。
3. 在桌面、有人看管、易于开盖的条件下短时合盖，Android 持续请求 `/health`，同时检查 Mac 是否真正保持服务和 AP；逐步延长测试时长。
4. 验证到时恢复、异常退出恢复和手动恢复；记录实际睡眠/唤醒事件。仅屏幕变黑或手机仍显示已连接，不算通过。
5. 通过电量及温度保护后，才做背包测试；MacBook Air 散热条件应以实测为准。

## 实现约束

- **每个阶段开始实现前都要做 GitHub 复用检查**：列出候选仓库、最近维护状态、许可、与需求的吻合点；把选中的仓库克隆到独立参考目录，核对具体代码后优先复用现有实现。复制代码时保留原许可、版权和来源/版本记录，只复制所需部分。不能因“已有项目”就跳过本机验收。
- 阶段 1/2 当前按开发放行门槛继续阶段 3/4，不把出行前实机验收标记为完成。合盖或背包模式真正启用前仍需短时合盖与恢复验证；8 小时稳定性在端到端翻译完成后再做。
- 网络层先用普通 HTTP/TCP 验证；阶段 3 按“松开发送”使用 HTTP POST。若后续需要边录边传，再评估 WebSocket。服务使用明确监听地址、超时和最大请求大小；当前本地热点 MVP 不要求配对密钥。
- Android 使用明确的本地 `Network` 建立连接；`WifiNetworkSpecifier` 需要系统交互，不能假设静默连接或所有机型支持双 Wi-Fi STA。
- 不把 `caffeinate` 或普通防空闲断言当作合盖可用的证明。`pmset disablesleep` 若用于实验，必须有独立、限时的恢复机制，并验证实际效果。
- 启用 AP 前必须有已验证的独立恢复途径：Mac 旁本地操作者可直接关闭 Internet Sharing，或一条单独的有线管理网络已实测可用。当前没有独立自动回滚；远程会话不得开 AP。
- 不在保护机制验证前进行无人看管的合盖或背包长测。
- 每阶段交付可复现步骤、原始日志和结论，明确区分“脚本通过”与“真实设备通过”。

## 第一轮交付物

- 阶段 1/2 的诊断、健康检查与日志工具。
- 网络建立与合盖测试的操作说明、恢复说明。
- 在当前可访问环境中完成的实际测试记录；物理 AP/Android/合盖项目保留待验收项，不宣称阶段通过。

## GitHub 复用审计（2026-09-28）

克隆副本在 `references/`，每个副本都保留自己的 `.git` 历史；具体 SHA、许可证、审阅结论和复用范围见 [REFERENCE_AUDIT.md](REFERENCE_AUDIT.md)。当前没有把第三方源文件复制进 MVP 工具：健康服务是小型标准库实现；合盖部分优先评估直接构建 ClamshellKeeper。后续阶段已有候选并已克隆，开始实现前仍要复核仓库状态、相关源码和许可证，不能把候选视作已批准的依赖。

### 阶段 1/2 本轮实测状态

- 当前首轮目标机器：Apple Silicon M5、macOS 26.6.2。已创建专属 `lo0` anchor `10.10.10.1/32`；用户在现场手动开启并关闭 Internet Sharing。Mac 健康服务收到热点网段 `192.168.2.2` 的两次 `/health` 请求，均返回 HTTP 200。阶段 1 开发放行门槛通过；8 小时稳定性推迟至出行前。
- 首次 AP 试验后 `en0` 恢复原 Wi-Fi 地址和默认网关。首次试验当时 ADB 断开，之后已重新连接并完成阶段 3 的 Wi-Fi 路由探测。测试时手机移动数据状态未获证实。熄屏、合盖及恢复机制尚未实测；没有修改 `pf` 或 `pmset`。
- 2026-09-29 阶段 3 开发放行门槛已通过：最终版 Android APK 安装到 AGT_AN00，用户按住录音并松开发送；Mac AP 客户端 `192.168.2.2` 的两次 `POST /transcribe` 均为 HTTP 200，手机显示模拟转录文本。ADB 同时有 15 次连续的 `wlan0` 路由 + `/health` 200。移动数据用量和长录音/错误提示边界尚未实测，详见 [STAGE_3_RUNBOOK.md](STAGE_3_RUNBOOK.md)。
- 2026-09-29 阶段 4：whisper.cpp `large-v3-turbo-q5_0` + Argos 1.9 四包先完成四路本机端到端推理；旧版 Android 经 AP 实机显示真实翻译，但「红场」专名误译。随后 Hy-MT2 直译修复所测“红场”长句，Luna 实现 Android 识别原文先显示、自动翻译、编辑后重译，以及 7B 默认运行配置。主代理校验了 7B 权重、同机 24 句比较、10 组回归、7B + Whisper 真实本地 HTTP 和 Android 离线构建。英文提示词改用英文目标语言名后，测试中的“车票→火车票”幻觉消失；日期和航班状态新增保守复核。出发地/目的地反转及金额和否定对应关系仍未自动证实，合成中文语音也曾被 Whisper 错听，不能宣称一般翻译质量全部通过。当前无 ADB 设备，新版热点实机和完全断网验收待完成。见 [STAGE_4_RUNBOOK.md](STAGE_4_RUNBOOK.md)、[STAGE_4_TRAVEL_QUALITY.md](STAGE_4_TRAVEL_QUALITY.md)、[STAGE_4_MODEL_COMPARISON.md](STAGE_4_MODEL_COMPARISON.md) 和 [STAGE_4_MT_COMPARISON.md](STAGE_4_MT_COMPARISON.md)。
- AP 可达地址不能按假设硬编码为 `bridge100`。`iml1111/tesla-screencast` 的 README 和代码报告 macOS Internet Sharing 的 `pf` 规则会阻断客户端访问 `bridge100` 地址，并展示了绑定全部接口、向客户端展示上游地址的做法；但它依赖 USB 上游，不证明无上游的 loopback AP 情况可达。必须对候选地址做 Android 发起的 TCP/HTTP 请求实测。
- ClamshellKeeper 源码审阅显示其管理 session 有持久 lease、单独 watchdog、三小时默认计时、20% 电量保护和热状态保护；watchdog 对登录 session 存活时的 app 异常提供恢复，但不能跨 logout/reboot。上游单测 33 passed、2 skipped、0 failed。

本轮实现、操作步骤及待设备验收项见 [STAGE_1_2_RUNBOOK.md](STAGE_1_2_RUNBOOK.md)。

## GitHub 现有项目调研（实施前）

| 项目 | 可复用之处 | 本 MVP 的处理 |
| --- | --- | --- |
| [zhuhuilin 的离线 Internet Sharing Gist](https://gist.github.com/zhuhuilin/01656866b3e73a677a434c21183b40d2) | 在 `lo0` 创建网络服务并把它作为 Wi-Fi 共享来源的 PoC；作者只报告了 Sonoma/Sequoia 上的测试 | 作为实验思路，不直接运行或复制脚本。其恢复脚本会删除 `lo0` 上所有额外地址并改系统共享配置，不适合在当前 macOS 26 上盲用。 |
| [E0min/ClamshellKeeper](https://github.com/E0min/ClamshellKeeper) | 有限时长、低电量和独立 watchdog 的合盖保持运行工具 | 阶段 2 优先评估从源码构建使用，而非重写一套电源守护；其默认监控的是 AI 工具进程，翻译服务需另行验证。安装需管理员权限且会写入有限 sudoers 规则。 |
| [yun-sangho/lidwatch](https://github.com/yun-sangho/lidwatch) | 合盖时事件驱动执行 `pmset displaysleepnow` | 仅解决显示屏状态，不解决合盖防睡眠。阶段 2 测出屏幕未关闭时再引入。 |
| [Luminet](https://github.com/officialbrandonsandoval-source/luminet) | Internet Sharing 状态检查、配置预览和诊断思路 | 其本地 loopback 模式尚列在 roadmap，不能作为已验证的无外网 AP 实现。 |

结论：目前没有发现一个已在本机 macOS 26 上验证、同时解决“无外网 AP + 合盖在线 + 自动恢复”的现成项目。阶段 1/2 先做可逆 PoC 和实测；优先复用成熟的显示/电源工具，不直接运行会全局修改网络配置的第三方脚本。

后续阶段的候选方向也需在编码前逐一落实：阶段 3 的 Android `AudioRecord`、OkHttp 与 Mac 服务端样例已审阅；阶段 4 已完成 whisper.cpp 与 Argos 选型和本机短样本检查，但在真实对话质量通过前不宣称功能验收；阶段 5 仍需查 macOS 电量、温度、心跳和恢复守护项目。候选不能只停留在 README：应克隆、审查相关源码、记录固定 commit，才决定复用范围。

## 依据

- [Apple：Mac Internet Sharing](https://support.apple.com/en-au/guide/mac-help/-mchlp1540/mac)
- [Apple：普通防空闲睡眠断言仍可能因合盖而睡眠](https://developer.apple.com/documentation/iokit/kiopmassertiontypepreventuseridlesystemsleep)
- [Android：请求本地 Wi-Fi 网络](https://developer.android.com/develop/connectivity/wifi/wifi-bootstrap)
- [Android：将 socket 绑定到指定 Network](https://developer.android.com/reference/android/net/Network)
