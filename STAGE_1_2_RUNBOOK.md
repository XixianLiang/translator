# 阶段 1/2 操作手册

历史状态：阶段 1 的 Mac 自建 AP 到 Android 浏览器 `/health` 获得过真实 HTTP 200；阶段 2 的 ClamshellKeeper 通过了上游单测和本机构建。2026-09-29 发现阶段 1 所用的持久化 `lo0` 网络服务可在重启后移除 `127.0.0.1`，因此该 AP 路径已暂停，不能再按历史验收结果直接使用。

当前工具保留只读诊断、明确地址绑定的 `/health` 服务，以及专属 loopback 网络服务的恢复脚本。脚本的 `setup` 路径已禁用。Internet Sharing 开关仍由 macOS 系统设置手动操作。

## 硬性恢复门槛

Internet Sharing 当前已关闭。先按下文移除持久化的 `Translator MVP Anchor`；在安全替代方案完成之前，不再使用旧 AP 路径。以后重做 AP 验收时，仍需 Mac 旁有人能够关闭共享，或有独立的有线管理连接。

若 Internet Sharing 正在运行，先在 Mac 本地到系统设置 > 通用 > 共享将其关闭，再执行 anchor teardown。不要从网络断开的 shell 强行重写 NAT plist 或清空 `lo0`。合盖试验的电源设置恢复命令是 `sudo pmset -a disablesleep 0`，执行后用 `ioreg -r -k SleepDisabled -d 1` 确认状态。

## 阶段 1：只读检查和可达性探测

```sh
bash tools/stage1_2_diagnose.sh
```

诊断输出 macOS/机型、网络硬件接口、`lo0`/`en0`/`bridge*` IPv4 地址、默认路由、Internet Sharing 只读状态、电源和 thermal 摘要。不会修改系统设置。

### loopback anchor 已停用（2026-09-29）

`Translator MVP Anchor` 持久化为 `lo0` 上的手动 IPv4 Network Service 后，重启时 `127.0.0.1` 曾消失，导致 AnyConnect、Clash Verge 等依赖本机 IPv4 listener 的软件故障。旧的 `setup` 和 `preflight` 命令已禁用。事故证据与恢复步骤见 [LOOPBACK_INCIDENT_20260929.md](LOOPBACK_INCIDENT_20260929.md)。

当前需要在 Mac 本机终端、确认 Internet Sharing 已关闭后，运行 `bash tools/stage1_ap_anchor.sh teardown --apply` 并输入管理员密码，将已创建的服务设为 Disabled。macOS 不允许删除 `lo0` 上唯一的服务。执行前可用 `status` 查看现状；执行后再检查该服务 `enabled=no` 且 `lo0` 有 `127.0.0.1`，重启后复核。不能只靠临时补回 `127.0.0.1` 代替停用持久化服务。

这个操作会使旧的 `10.10.10.1` AP 实验路径失效。下方 HTTP/TCP 记录是历史验收步骤，**在安全替代方案完成之前不要按旧步骤重新开启 AP**。

### HTTP/TCP 验收（历史记录，当前不可执行）

以下是旧服务仍在时的测试记录，不能作为当前操作步骤。首次实测曾证明 Android 浏览器可访问绑定在 `10.10.10.1` 的服务；但持久化服务随后造成 loopback 故障。不能默认 `bridge100` 可访问。Internet Sharing 的 macOS `pf` 规则可能阻断对 bridge 地址的客户端连接。Tesla Screencast 项目记录了这类行为，但其“上游地址”策略依赖 USB 上游，不适合作为本机 AP 可达性证据。

```sh
MAC_IP=10.10.10.1  # 示例；根据实际可达的 Mac 接口地址调整
/usr/bin/python3 tools/stage1_health_server.py --bind "$MAC_IP" --port 8765
```

Android 浏览器访问 `http://<同一候选IPv4>:8765/health`。必须看到 HTTP 200 和 Mac 日志中的手机来源地址。手机已关联、拿到 DHCP 地址或能 ping 网关都不算通过。Mac 上当前默认的 Python 3.11 解释器在现有 LAN 试验中不能接收入站请求；系统自带 `/usr/bin/python3` 已通过 Android 实机请求，因此手册使用后者。若更换解释器，应重新验证 macOS 防火墙和本地网络权限。

手机通过 USB 保持 ADB 连接时，可在另一个 Mac 终端运行自动探测。脚本每次先确认手机到目标 IP 的路由走 `wlan0`，再从手机执行 HTTP 请求，CSV 记录每次结果。USB 连接会给手机供电，因此这个日志只用于网络稳定性验收，不用于手机耗电测量。

```sh
/usr/bin/python3 tools/stage1_android_probe.py --host "$MAC_IP" --port 8765 --duration 28800 --interval 10
```

测试期间关闭手机移动数据和 Mac 上游连接，计划门槛为 8 小时。未知接口地址时服务不会自动绑定 wildcard。断线后检查 CSV、Mac 服务日志和 `pmset -g log`，记录重连时长。

## 阶段 2：合盖保护与分级实测

### 已审阅的保护工具

阶段 2 复用候选 [ClamshellKeeper](references/ClamshellKeeper/README.md)，MIT 许可，源码 commit 记录在 [REFERENCE_AUDIT.md](REFERENCE_AUDIT.md)。它默认 3 小时自动关闭，电池供电降到 20% 结束会话，严重 thermal 状态结束会话，并由单独 watchdog 在登录会话中监视父进程、heartbeat 和 deadline。首次需要的 Limited Power Access 仅允许固定的两条 `pmset -a disablesleep 1/0` 命令。其 watchdog 不能跨注销或重启恢复；运行期间仍应在有人看管、通风桌面上操作。

已在本机完成上游单测和构建，app 位于 `references/ClamshellKeeper/build/ClamshellKeeper.app`。首次不要启用管理员权限；需要重建时：

```sh
cd references/ClamshellKeeper
swift test
./Scripts/build-app.sh
```

在菜单栏 app 确认 1 小时计时、电池保护、thermal 保护和 recovery command 后，再按其 README 安装受限权限规则。首次试验只在电源接入、桌面通风、有人看管时进行；检查菜单栏倒计时和 `pmset -g | grep SleepDisabled`。到时应恢复 `SleepDisabled 0`。应用异常退出可验证 watchdog 路径，但须按上游说明不要登出/重启来做第一次保护测试。

本机 `swift test --cache-path /private/tmp/clamshell-swift-cache --scratch-path /private/tmp/clamshell-swift-build` 通过：33 tests、0 failures、2 skipped；app 本地构建和代码签名校验通过。没有运行上游安装或权限变更脚本。

### 出行前按顺序进行的实测

1. 盖开、屏幕关闭：用 `stage1_android_probe.py --duration 300 --interval 2` 连续请求 `/health`，同时记录 AP 与服务状态。
2. 盖开、连接电源、桌面通风：短时合盖；验证手机端 HTTP 请求真的到 Mac，记录系统睡眠/唤醒日志。
3. 验证计时到期、手动关闭、服务进程退出和低电量恢复。不得拔电后在低电量下开始第一次合盖试验。
4. 只有前述步骤通过后再延长桌面测试；背包场景另设温度、电量保护和看护，不以“手机还连着 Wi-Fi”代替 Mac 服务探测。

首轮目标是当前 M5 Air、macOS 26.6.2；M4 Air 留待后续重复。Android AGT_AN00 已加入目标 AP，短时 HTTP 可达性已通过；8 小时稳定性和合盖实测未完成，因此阶段 1/2 尚未全部验收。

试验前只读快照：macOS 26.6.2 build 25G83；`lo0=127.0.0.1`、`en0=192.168.21.3`，当时没有 `bridge100`；Internet Sharing 当时关闭。`pmset` 当时显示 Battery Power、SleepDisabled 未启用；`pmset -g therm` 无热警告。anchor preflight 四项均通过；ADB 当时显示手机 `AGT_AN00` authorized。后续现场 AP 结果见文末。

### 本轮无破坏验证

- `bash -n tools/stage1_2_diagnose.sh tools/stage1_ap_anchor.sh`：通过。
- anchor `status`、`preflight`、setup/teardown 默认 dry-run：通过；此项是在创建网络服务前运行的。
- `stage1_2_diagnose.sh`：完成只读快照，硬件列表和 thermal 状态可读取。
- 健康服务绑定当前 Mac LAN 地址，用系统 `/usr/bin/python3`；Android 通过现有路由器 Wi-Fi 请求 `/health` 返回 HTTP 200，Mac 日志记录手机地址。新的自动探测脚本在该网络连续 3 次均为 HTTP 200、路由为 `wlan0`。这验证了探测工具，**没有验证 Mac 自建 AP**。
- ClamshellKeeper 上游单测：33 passed、2 skipped、0 failed。

### 首次 AP 现场试验（2026-09-28）

用户在 M5 上执行 `stage1_ap_anchor.sh setup --apply`，专属 `lo0` 服务创建成功，地址为 `10.10.10.1/32`。第一次手机浏览器测试报告连接失败；当时健康服务没有收到手机请求，ADB 探测从开始就显示 `no devices/emulators found`，无法定位第一次失败的环节。

用户随后重新测试并报告成功。Mac 健康服务在本地时间 23:53:41 收到来自热点网段 `192.168.2.2` 的两次 `GET /health`，均返回 HTTP 200；浏览器随后请求 `/favicon.ico` 得到预期的 404。这是 Mac 自建 AP 到本地服务的真实 HTTP 可达性证据。测试后 Internet Sharing 已关闭，Mac 的 `en0` 恢复 `192.168.21.3` 和原默认网关；专属 anchor 服务及健康服务暂留以便后续验收。阶段 1 的短时连通性已过，8 小时稳定性仍待测。ADB 当前未连接，无法证明测试时移动数据的开关状态或运行自动路由探测；后续稳定性测试前先恢复 USB ADB，并关闭 Android 移动数据。阶段 2 的熄屏、合盖和恢复测试仍未执行。
