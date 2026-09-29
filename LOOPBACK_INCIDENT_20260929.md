# 2026-09-29: loopback 地址被持久化网络服务覆盖

## 已确认的事实

- 故障诊断记录显示 `lo0` 有 `10.10.10.1`，却没有 `127.0.0.1`；AnyConnect 对 `127.0.0.1:29754` 的 bind 返回 `EADDRNOTAVAIL`。用户恢复 `127.0.0.1` 后，AnyConnect 和 Clash Verge 均恢复。
- 本次只读检查显示 `Translator MVP Anchor` 仍是启用的 macOS Network Service，绑定 `lo0`，手动 IPv4 地址为 `10.10.10.1/32`。项目 `.state/ap-anchor.state` 记录它由 `tools/stage1_ap_anchor.sh` 创建。Internet Sharing 已关闭，当前 `lo0` 同时有 `127.0.0.1` 和 `10.10.10.1`。
- 项目脚本曾调用 `networksetup -createnetworkservice 'Translator MVP Anchor' lo0` 和 `networksetup -setmanual 'Translator MVP Anchor' 10.10.10.1 255.255.255.255`。创建时若 `127.0.0.1` 消失，脚本只在当前进程补回一次；没有重启后的保护。
- 在本项目及常见 LaunchAgent/LaunchDaemon 目录中未发现重放该地址的 Translator 启动项。持久化的 Network Service 本身足以解释重启时重新应用地址；本轮未重启主机重现，因此不声称已排除系统中所有其他启动项。
- 后续检索发现[同类 `lo0` 热点做法的公开讨论](https://superuser.com/questions/1811625/create-network-option-missing-on-macos-sonoma-despite-legacy-networks-being-enab/1815931)：有人报告关闭共享后本机开发工具仍异常，另有人明确遇到 `127.0.0.1` 的 `EADDRNOTAVAIL`。这与本机症状吻合，但不能据此断言所有使用者都会遇到。所参考的 [Gist](https://gist.github.com/zhuhuilin/01656866b3e73a677a434c21183b40d2) 没有声称做过重启后的回环地址验证，setup 脚本也未检查该条件。

## 处置

`tools/stage1_ap_anchor.sh setup` 和 `preflight` 现已禁用。首次尝试 `teardown --apply` 时，macOS 拒绝删除 `lo0` 上唯一的网络服务，报错 `You cannot remove Translator MVP Anchor because there aren't any other network services on Loopback`；配置没有改变。脚本现改为核对专属状态标记、服务设备、IP、Internet Sharing 关闭状态后，将这个服务设为 **Disabled**，并验证 `127.0.0.1/8`，必要时补回。[Apple 文档](https://support.apple.com/en-gb/105129)将“Make Service Inactive”列为停止使用特定 Network Service 的方式；是否防止本机重启后的故障，还须实测。

在 Mac 本机终端运行：

```sh
cd /Users/atria/coding/translator
bash tools/stage1_ap_anchor.sh status
bash tools/stage1_ap_anchor.sh teardown --apply
bash tools/stage1_ap_anchor.sh status
ifconfig lo0
```

即时验收条件：`status` 显示 `present=yes`、`enabled=no`、`loopback_127=present`；`networksetup -listallnetworkservices` 在 `Translator MVP Anchor` 前显示 `*`（已停用）。重启后再检查该服务仍为 Disabled、`127.0.0.1` 存在，并确认 AnyConnect 与 Clash Verge 正常启动，才能验证重启故障已消除。

用户已在本机执行更新后的 `teardown --apply`，脚本报告停用成功。随后只读核查确认：服务列表为 `*Translator MVP Anchor`、`lo0` 仅保留 `127.0.0.1`（以及 IPv6 loopback）、`127.0.0.1` 的本机 TCP bind 成功，Internet Sharing 关闭。用户于 2026-09-29 重启后再次核查：`stage1_ap_anchor.sh status` 报告 `enabled=no`、`loopback_127=present`、`anchor_10_10_10_1=missing`、`internet_sharing=disabled`；`ifconfig lo0` 仍有 `127.0.0.1/8`，服务列表仍为 `*Translator MVP Anchor`。**重启后的网络服务和回环地址恢复已通过**；本轮未单独检查 AnyConnect/Clash Verge 的启动状态。

停用该服务后，原本依赖 `10.10.10.1` 的 Mac 自建 AP 实验路径暂停。项目不能再用启用状态的持久化 `lo0` 手动 IPv4 Network Service 实现该路径；新的方案必须在隔离测试中证明重启前后 `127.0.0.1` 均保留，才可重新启用。
