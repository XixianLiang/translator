# GitHub 复用审计

检查日期：2026-09-28 至 2026-09-29。以下 SHA 固定了本次实际审阅的 checkout；`references/` 下的克隆用于后续摘取最小所需代码。只有许可证明确且代码适配时才复制，并保留上游版权/许可证与来源。没有把不兼容或未授权代码粘贴进 MVP。

| 阶段/项目 | 检出的 commit；许可/维护信息 | 实际代码检查和决定 |
| --- | --- | --- |
| 1 `zhuhuilin` 离线 Internet Sharing Gist | `cac9564a3a7d`，2025-11-25；未找到许可证声明 | 已审阅 setup/remove/restore 三个脚本。setup 会创建 lo0 网络服务并设手动 IPv4；它不验证重启后 `127.0.0.1`，README 只称在 Sonoma/Sequoia 测过。remove 会改 NAT plist、launchd 与服务状态并保留 lo0 服务；restore 会移除全部非 loopback 地址和其他 lo0 服务。不能复制/执行这些全局清理逻辑。后查到[同类 lo0 操作的公开故障报告](https://superuser.com/questions/1811625/create-network-option-missing-on-macos-sonoma-despite-legacy-networks-being-enab/1815931)：有人在关闭共享后仍遇到开发工具故障，另有人明确报告 `127.0.0.1` 的 `EADDRNOTAVAIL`。这是同方法的独立反例，不等于 Gist 作者本人确认了同一故障；本机故障则已实测。此前未把这些反例纳入复用审计，是审查遗漏。 |
| 1 `iml1111/tesla-screencast` | `596f2bb2fa79`，2026-07-10；MIT | 审阅 `NetworkUtils.swift`、`LocalServer.swift`、README：服务监听 `0.0.0.0`；AP 展示地址选择默认路由/上游 IP，作者报告 `pf` 阻断 bridge100 地址；工作流要求 iPhone USB tether。可借鉴“实测地址、客户端主动 TCP 请求”原则；无外网 AP 未验证，且 wildcard 不适合本服务，未复制代码。 |
| 1 `Afcoo/ThruRNDIS` | `0125f5e636afa2a2013e3007b74df2668fccf4be`；MIT | 审阅 `NetworkRouteController.swift` 与 `NetworkRouteSystemConfigurationService.swift`：创建 `feth` 对、Ethernet Bond 和 Network Service，以 `bondmode static` 加入 `feth`，并按所有权回滚。其目标为 VM/RNDIS 网络，未测试本机 Internet Sharing → Wi-Fi。当前脚本只复用这些公开系统命令的配置顺序和清理思路，未复制 Swift 源码；详见 [NETWORK_LINK_V2.md](NETWORK_LINK_V2.md)。 |
| 2 `E0min/ClamshellKeeper` | `b6a57bac42ea`，2026-07-11；MIT | 审阅 main、Core lease/watchdog、README、sudoers/build 脚本。使用有限计时、电量/thermal guard、独立 watchdog 的路径优先作为受控实机试验工具。没有复制：本机上游单测 33 通过、2 跳过、0 失败。源码构建预览，需本人安装；watchdog 不跨登出/重启。 |
| 2 `llmpolska/codex-clamshell` | `f9fe4ed8f079`，2026-08-11；MIT | 代码轮询 Codex Desktop 的特定 power assertion，并由 LaunchDaemon 改 `pmset`。其 README 报告 Apple Silicon/macOS 26.6.1；不监控翻译服务且无电量/热保护，只作对照，不适用为 MVP 守护。 |
| 2/5 `RobGruhl/hot-bag` | `bfccbed74797`，2026-09-28；MIT | 审阅 README 与 watchdog/CSV 采样方向。面向手机 tether 与网络连通性；`LOW_BATT_ACTION=sleep` 默认关闭。可作为后续传感器/日志参考，不作离线网络和出行保护方案。 |
| 3 `aahlenst/android-audiorecord-sample` | `dd872ced0c93`，2017-06-08；Apache-2.0 | 审阅 `AudioRecordActivity.java`：可参考 AudioRecord 生命周期及 PCM 读取；固定 44.1 kHz、旧 support library、写公共存储，需摘取并适配 16 kHz/现代 Android；不整段复制。 |
| 3 `square/okhttp` | `40a3b8749dea`，2026-09-16；Apache-2.0 | 维护活跃、含 WebSocket 客户端。可优先用官方 API，而非自写 socket；只引入依赖和需要的 API 调用，不复制大块实现。 |
| 3 `deepgram/examples` | `66ed79166ad6`，2026-04-16；未发现仓库根 LICENSE | Android Kotlin sample 的 AudioRecord 是 16 kHz mono、100 ms PCM chunk，但 WebSocket 指向 Deepgram 云端。源码不能确认许可，也违反完全离线，故不复制；仅做功能形状参考。 |
| 3 `yatapone/SampleWifiConnector` | `d6cc9792b52c`，2023-09-18；未发现 LICENSE | `Wifi.kt` 展示 WifiNetworkSpecifier / Suggestion；时间较旧且许可缺失，不复制。阶段 3 实施前以 Android 官方 API 和当前 target SDK 重做。 |
| 3 `neboyang/VoiceChanger` | `6d327e94e6b553a99b3a8d908b710d8f87456045`；Apache-2.0 | 实审 `VoiceRecorder.kt`（233 行）及 `AudioConfig.kt`（24 行）。录音数据流式写入 File，并带暂停/恢复、RMS、StateFlow、CompletableDeferred；需要 Kotlin 插件、coroutines、AndroidX annotation 和 Java/Kotlin suspend 桥接。当前 MVP 只需约 55 行 AudioRecord 采集并直接上传内存 PCM；复制上游会新增两个源文件约 257 行与 3 组依赖，还引入本任务不需要的 PCM 文件落盘，总代码/依赖反而更多，故不复制。只借鉴 16 kHz PCM 配置原则。 |
| 3 `Dimowner/AudioRecorder` | `e6aa787ad8dc4223ed50a8c6cd98f3fecd686a0e`；Apache-2.0 | 复查其 `LICENCE`、项目 `AGENTS.md` 与双 V1/V2 完整录音应用结构，包含 UI、Compose、Hilt、Room、文件持久化及前台服务。它不是按住松发录音组件，整 App 移植远超阶段 3 需要；未复制。 |
| 4 `ggml-org/whisper.cpp` | `d09f61a708f3487afa956ff578e60eae5e7a233c`，2026-09-24；MIT | 实审 README、Metal 构建参数、`whisper-server` 与 `/inference`。选用常驻服务和官方 CLI，使用 `large-v3-turbo-q5_0`；16 kHz mono PCM 在内存中封装 WAV，禁用 Whisper 翻译。Apple M5 上 Metal 启动和短样本识别通过。实作和性能记录见 [STAGE_4_SELECTION.md](STAGE_4_SELECTION.md) 与 [STAGE_4_RUNBOOK.md](STAGE_4_RUNBOOK.md)。 |
| 4 `argosopentech/argos-translate` | `17ed1a9b055c5ba1b51d76b683bbb0c64e2a4a88`，2026-08-08；MIT | 使用官方 Python API/`translate()` 和内置英文 pivot，不复制推理实现。安装 Argos 1.9.0，固定俄英、英俄、英中、中英四包；四路短样本与 HTTP bridge 均通过。包内 README 列训练语料署名，但权重无单独清晰许可证声明，因此目前限此机个人评测，不打包或分发模型；见 [STAGE_4_SELECTION.md](STAGE_4_SELECTION.md)。 |
| 4 `argosopentech/argospm-index` | `ff90de60728f7c1338ff6b75974e4c89b2442d22`，2026-06-27；MIT/CC0 | 固定 index checkout 中的 Argos Translate 1.9 四个模型包 URL；保留其包内 README 和下载归档校验值。索引仓库的许可不替代各翻译权重的授权；发布前仍需单独核查权重许可。 |
| 4 `Tencent-Hunyuan/HY-MT` | `13c207d7ac1f`，2026-06-01；Tencent HY Community License | 1.8B/7B 推理依赖 Transformers/torch 路径，模型许可含地区限制与 AUP/署名义务；不能假设在任意地点可用，也不应直接当 16 GB Mac 最佳选择。需在模型授权允许地区审查 GGUF/MLX 候选并实测。 |
| 4 质量修订 `Tencent-Hunyuan/Hy-MT2` | `ff1903ecaa724e10951a23c16817a2413c752b35b`；Apache-2.0 | 已克隆并审阅官方模型提示词和术语提示示例。它与上行旧版 `HY-MT` 是不同项目；中俄可直接翻译，避免 Argos 的英语中转。本机采用其 MLX 4-bit 转换权重，以 chat template 和确定性解码实测旅行短句；详见 [STAGE_4_TRAVEL_QUALITY.md](STAGE_4_TRAVEL_QUALITY.md)。 |
| 4 质量修订 `mlx-community/Hy-MT2-1.8B-4bit` | Hugging Face 模型文件；Apache-2.0，`model.safetensors` SHA-256 `a9cecbc77050b86b2fa3df3a8941d34ed3585cdbcce07bd64b3da289d50537c6` | 已下载到忽略提交的 `models/Hy-MT2-1.8B-4bit`，本机以 MLX 加载并运行。需从本地路径启动，运行期间不下载权重。转换版权与上游权重许可均应随模型保留。 |
| 4 质量升级 `ailuntx/Hy-MT2-MLX` | `853659823e1df3f919dcd8d5c34099ca632cf5c6`；仓库 `LICENSE.txt` 为 Apache-2.0 | 已克隆至 `references/Hy-MT2-MLX` 并审阅 MLX 转换与使用说明；现有服务继续调用已安装的 `mlx-lm` 官方 API，没有复制上游脚本。 |
| 4 质量升级 `mlx-community/Hy-MT2-7B-4bit` | Hugging Face 模型 revision `9b7204bdb161490a8ce49ce607c1310cc3fd03ad`；Apache-2.0，权重 SHA-256 `3f4ae381527394ed768ca8eed3cf69940d9d54415bf555c26072d6c0d5f94a42` | 已下载到忽略提交的 `models/Hy-MT2-7B-4bit`，本机 MLX 离线加载和 24 句旅行对比通过；现为默认模型。保留 1.8B 显式回退。质量细节见 [STAGE_4_MODEL_COMPARISON.md](STAGE_4_MODEL_COMPARISON.md)。 |
| 4 质量对照 `ianperaltahirujo/palimpsest` | `a484c2163fd90d9e4429a53dfaaaddcc614ff85b`；Apache-2.0 | 审阅实体保护、边界匹配与回填检查。项目面向在线西英文档翻译；本机 Argos 试验发现占位符可丢失，因此只借鉴保守校验思路，不复制其代码或移植整套流程。 |
| 4 UI `sync-kyoto-jp/parley` | `e01334fd770940566a5be06df68300b4335252f5`；Apache-2.0 | 审阅 `TranslationScreen.kt` 中双方语言方向、对话字幕卡片及按住说话的交互形状。该项目依赖 Kotlin Compose、云端实时会话与自身会话架构，不适合移植到当前 Java + AudioRecord/OkHttp 客户端；只用作交互参考，没有复制源码。 |
| 4 对照 `OpenNMT/CTranslate2` | `639afb3c4141a1146af476dd00af3102d60fcbfc`；MIT | 官方 `docs/guides/transformers.md` 提供 M2M100 直接翻译调用；克隆后用其 API 测试量化模型。实际「红场」样句仍误译，故未替换 Argos；见 [STAGE_4_MT_COMPARISON.md](STAGE_4_MT_COMPARISON.md)。 |
| 4 对照 `tkarim45/offline-speech-translator` | `295071ff8537e7574af36241a9ad5831da198bc4`；MIT | `src/s2s.py` 提供 CTranslate2 翻译适配参考，但其 ASR 限英语且带 TTS/桌面交互，不适合整体复用；未复制。 |
| 5 `junaidxabd/lidless` | `7f17aaca11bc6228bed48b9265d63b9e576cdea7`，2026-07-17；MIT | 克隆后审阅电量下限、热保护、会话时长、XPC 心跳与 helper 恢复。Core 151 个测试通过；本机以覆盖签名团队参数的 xcodebuild 构建通过，尚未安装或开启合盖保护。比当前仅登录会话内的 watchdog 有更完整恢复路径，待阶段 5 实机试验。 |

## 已完成的克隆

`references/` 包含上述克隆。此目录不安装或运行任何上游脚本。各目录自己的 `.git` 可用于检查完整历史、许可证和变更；复制时需将对应许可证及来源版本放入新文件头或 NOTICE。当前 workspace 本身尚无 Git 元数据。
