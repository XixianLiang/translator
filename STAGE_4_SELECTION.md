# 阶段 4 选型与实现交接（2026-09-29）

## 决定

- **语音识别：**直接构建并运行 [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp) 的 `whisper-server`，监听本机 IPv6 loopback `::1`；先用多语言 `large-v3-turbo-q5_0`（约 547 MiB）。其服务常驻加载模型，已有 `/inference` HTTP 接口。上游 MIT，当前克隆 `d09f61a708f3487afa956ff578e60eae5e7a233c`（2026-09-24）。[模型列表](https://github.com/ggml-org/whisper.cpp/blob/master/models/README.md)与 [OpenAI Whisper](https://github.com/openai/whisper) 均有明确来源和许可。若实测质量或延迟不足，再比较更大模型。
- **文字翻译：**直接依赖 [argosopentech/argos-translate](https://github.com/argosopentech/argos-translate) 的 Python API，当前克隆 `17ed1a9b055c5ba1b51d76b683bbb0c64e2a4a88`（2026-08-08），代码 MIT/CC0。模型包按 [argospm-index](https://github.com/argosopentech/argospm-index) 克隆 `ff90de60728f7c1338ff6b75974e4c89b2442d22`（2026-06-27）固定版本 `1.9`，首轮安装 `ru→en`、`en→zh`、`en→ru`、`zh→en` 四包。`ru↔zh` 经英语转一次；`en↔ru` 直接翻。模型必须在开 AP 和断网前预下载，本地推理禁止更新索引或联网。
- **为什么先用这组：**两个项目都有现成离线推理实现，16 GB Mac 能容纳其模型；仅需薄的协议桥接。Argos 经英语转译可能影响俄中质量，所以真实口语质量是验收门槛，不把选型当成质量已通过。
- **暂不选 HY-MT：**[Tencent HY-MT](https://github.com/Tencent-Hunyuan/HY-MT) 的 1.8B/7B 支持直接俄中，值得作为质量对照，但 `License.txt` 明确排除欧盟、英国、韩国地域使用，并有其他再分发义务。当前没有用户行程范围信息，故不作为随身 MVP 默认依赖。若 Argos 质量不足，再做清楚地域条件的对照测试。

## 查证记录

| 项目 | 核查结果 |
| --- | --- |
| whisper.cpp | GitHub 项目 MIT；本地 README 明确 Apple Silicon Metal、量化模型和 `whisper-server` 监听地址；`examples/server/README.md` 提供 `/inference` multipart 调用。服务只暴露 loopback，Android 仍仅访问现有 Mac AP 服务。 |
| Argos Translate | GitHub 项目 MIT；本地 README 和源码提供模型安装、`translate()` 与离线 pivot；`argospm-index/index.json` 当前有上述四个方向的 1.9 包。模型包自己的 README 罗列 OPUS 等训练语料与署名要求，但**未给权重一个单独、清晰的许可证声明**。本阶段仅在此机个人评测使用，不打包或发布模型；发布前必须补足权重授权核查。 |
| HY-MT1.5 | 官方仓库 2026-06-01 克隆 `13c207d7ac1f93d54e96385a89bcd076d06a5579`；官方 README 有 1.8B、量化 GGUF 和俄中英语种，官方 `License.txt` 有地域限制。 |

四个 Argos 1.9 包的服务器 `Content-Length` 分别为 `ru_en` 156,239,112、`en_zh` 70,743,021、`en_ru` 195,746,693、`zh_en` 74,481,402 字节，总计约 497 MB；`en_ru` 包已在本机下载并查看 README/metadata。以上尺寸是下载包大小，运行内存仍须实测。

## Luna 实现边界

1. 保留阶段 3 的 `POST /transcribe`、请求 ID、音频大小与时限检查、显式 AP 监听地址；按阶段 4 交互修订移除配对密钥。Android 提供中文↔俄语、英语↔俄语语言组和两个方向明确的按住说话按钮。
2. Mac 将已验证的 16 kHz mono PCM 包装为内存 WAV，送 loopback `whisper-server /inference`，明确传 source language 且禁用 Whisper 翻译；把识别原文交给 Argos。返回 JSON 保持 `text` 字段为译文，另给 `source_text`、方向、耗时，Android 同时显示原文与译文。
3. 提供一条离线可复现的模型安装/校验与启动命令。模型文件及录音不提交、不打印音频内容；无云服务、无运行时下载。优先调用上游 CLI/API，不粘贴推理内核。
4. 先在 Mac 本地用英语、俄语和中文真实音频做完整链路及断网测试，记录译文、延迟、内存和模型体积；我再验收 Android AP 实机往返。质量不合格则进行 HY-MT 等替代模型对照，不能宣称阶段 4 完成。

## 极简上下文

阶段 1：Mac M5 16 GB 的无外网 AP + Android `/health` 200 已通过。阶段 2：ClamshellKeeper 源码、33 单测与构建通过；合盖长测推迟。阶段 3：Android 按住录 16 kHz PCM、松开发 `POST /transcribe`，Mac AP `10.10.10.1:8766` 收到两次 200，手机显示模拟文本，已通过。当前 AP 关闭，恢复正常上网；不可远程打开 AP。用户要求我查选 GitHub 项目，Luna 实现，我验收。`MVP_PLAN.md`、`REFERENCE_AUDIT.md`、`STAGE_3_RUNBOOK.md` 为详细记录。
