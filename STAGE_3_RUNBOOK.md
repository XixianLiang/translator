# 阶段 3：按住录音与本地模拟上传

> 2026-09-29 网络事故：本手册中的 `10.10.10.1` AP 操作属于历史验收记录。持久化 `lo0` 服务的创建路径已禁用；停用现有服务的步骤见 [LOOPBACK_INCIDENT_20260929.md](LOOPBACK_INCIDENT_20260929.md)。在安全替代方案完成前不要重开旧 AP。

目标：手机先手动加入 Mac 自建 Wi-Fi，按住录制 16 kHz、16-bit、单声道 PCM，松开发 HTTP 请求到 Mac，显示模拟文本及状态/错误。此阶段不含 ASR 或翻译，也不发任何云请求。

## GitHub 复用记录

实施前复查了 `references/android-AudioRecord-sample`（commit `dd872ced0c933c39257b3cd18fc89788fba94967`，Apache-2.0，2017）：`AudioRecordActivity.java` 展示 AudioRecord 初始化与读取；只复用 Android 平台 API 用法，没有复制源文件。复查了 `references/okhttp`（commit `40a3b8749deaacf60a04c890aed052cb14ad36ee`，Apache-2.0，2026-09-16）：维护中的 HTTP API，作为 Maven `com.squareup.okhttp3:okhttp:4.12.0` 依赖使用；没有复制库源码。`references/SampleWifiConnector` 位于该名称路径，commit `d6cc9792b52cade44a48cc1c6d227b54b59fd431`，未发现许可证文件，未复制。`references/deepgram-examples` 的 Android 例子指向云端，且该 checkout 未确认仓库许可证，不复制。新增复查 `references/neboyang-VoiceChanger` commit `6d327e94e6b553a99b3a8d908b710d8f87456045`、Apache-2.0：录音器源码 233 行，另有 24 行音频配置；需 Kotlin 插件、coroutines、AndroidX annotation 和 suspend 桥接，且录音写入文件。MVP 的 AudioRecord 捕获约 55 行，直接在内存交给上传层；复用上游会额外加入约 257 行源码和 3 组依赖，同时增加不需要的磁盘录音，所以没有复制。新增复查 `references/Dimowner-AudioRecorder` commit `e6aa787ad8dc4223ed50a8c6cd98f3fecd686a0e`、Apache-2.0：它是完整录音应用，不是按住松发录音组件，移植成本过高。未复制任何第三方源文件，故 Android App 无额外第三方源码 NOTICE 要求；许可证与审阅源码保留在 references checkout。

## Mac 服务

先由用户手动开启 Internet Sharing，并让 Mac 保持在旁；本说明不切换网络共享。已有阶段 1 健康服务占用 8765；本端口默认为 8766。启动 mock 服务：

```sh
cd /Users/atria/coding/translator
/usr/bin/python3 tools/stage3_mock_server.py
```

服务只绑定显式 IPv4（默认 `10.10.10.1:8766`），拒绝 wildcard/DNS 绑定。`POST /transcribe` 请求体为 `audio/L16; rate=16000; channels=1`（服务也核对 16-bit 参数），最多 2 MiB，PCM 字节数必须为偶数，单次 body 上传总限时 10 秒。最多缓存 128 个 `X-Request-ID` 与 PCM SHA-256；相同 ID 和音频重放原响应，ID 配不同音频返回 409。不会保存音频或向外发送。此本地网络 MVP 不设配对密钥，同热点设备可访问服务。终端按 Ctrl-C 停止。

## Android 构建与安装

安装 Android SDK（API 35）、JDK 17 或更新版本后：

```sh
cd /Users/atria/coding/translator/android
./gradlew assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

若此 Mac 的 Java 网络请求走到未运行的本地代理 `127.0.0.1:7890`，本次构建已验证可在该单条构建命令中清空代理属性（不改全局网络设置）：

```sh
JAVA_HOME="$(/usr/libexec/java_home -v 17)" \
JAVA_TOOL_OPTIONS='-Dhttp.proxyHost= -Dhttps.proxyHost= -DsocksProxyHost=' \
./gradlew --no-daemon assembleDebug
```

首次启动允许麦克风权限。侧边栏填写 Mac 地址 `10.10.10.1:8766` 并选择语言组；首页按住“我说”或“对方说”录音，方向会显示在按钮上，松开后发送。应用只接受该 IPv4 字面端点和端口、不使用代理、不跟随重定向；只扫描 Android Wi-Fi Network，并要求恰有一个 Wi-Fi Network 持有已实测的客户端网段 `192.168.2.x` 地址，再用该 Network 的 `SocketFactory` 建连。蜂窝网络不会成为上传 socket 的网络；Wi-Fi 不可用、AP 网段变化或匹配网络不唯一时失败关闭。`192.168.2.x` 只根据本次 M5 AP 实测，若目标 AP 将来分配其他网段，必须先现场复测并更新校验。界面显示原文、模拟英文中转（俄中路线）、译文及错误状态。

## 当前验收记录

- GitHub checkout SHA 和许可/复用决定：以上记录已复核。
- 初版阶段 3 的 HTTP 检查曾包含密钥鉴权；阶段 4 交互修订已删除这项协议要求。当前实现的本机 keyless HTTP smoke 覆盖四条 route、俄中路由中转字段、无密钥上传、错误 route/request ID/PCM 和同 ID 重放。旧的错误密钥用例不再适用。
- Gradle wrapper 8.10.2 + Android Gradle Plugin 8.5.1 的 `assembleDebug` 已由主代理实测通过，生成 `android/app/build/outputs/apk/debug/app-debug.apk`。命令见上节；需单次清空失效系统代理属性。Build Tools 显式使用本机已安装的 36.0.0。构建有 AGP 对 compileSdk 35 的支持版本警告与 deprecated API 提示。
- 2026-09-29 现场 M5 + AGT_AN00 实测：最终版 APK 重新构建并通过 `adb install -r` 安装，麦克风权限已授予；用户加入 Mac 自建 AP，按住说话后松开，手机显示“【模拟转录】收到一段 16kHz 单声道录音”。Mac 服务日志在本地时间 00:18:37、00:18:43 收到热点客户端 `192.168.2.2` 的两次 `POST /transcribe`，均返回 HTTP 200。USB ADB 探测在 AP 开启期间连续 15 次确认到目标地址路由为 `wlan0` 且 `/health` 返回 200；AP 开启前和关闭后出现的超时不计入这一窗口。测试后 Internet Sharing 已关闭，Mac 默认路由恢复 `en0`；后台健康/模拟服务和探测进程已停止。阶段 3 的真实录音上传与模拟回复开发门槛通过。
- 尚未单独做的边界实测：手机断线提示、连续长录音、App 退后台时录音生命周期、移动数据用量读数。代码强制上传 socket 使用匹配 AP 网段的 Wi-Fi Network；这只能约束本 App 的上传，不能阻止其他手机应用使用蜂窝网络。
- 阶段 1 的 AP 短时 `/health` HTTP 200 已在 `STAGE_1_2_RUNBOOK.md` 记录；它不代替本阶段上传实机验收。8 小时与合盖长测仍按用户指示延期。
