# 新连接链路：Mac 内建虚拟网卡与 Wi-Fi 热点试验

## 当前方案：`feth` + Ethernet Bond（待本机实测）

约束是只用这台 Mac 和 Android 手机，不依赖外置路由器、网线、第二台设备或外网。继续保持 **Mac 发 Wi-Fi、Android 只作 Wi-Fi 客户端**。`lo0` 旧服务保持停用。

macOS 内建的 `feth` 可创建一对互连的虚拟以太网端口。`feth` 本身无法作为普通网络服务加入系统配置；[ThruRNDIS](https://github.com/Afcoo/ThruRNDIS) 在 macOS 26.6 上采用「`feth` → Ethernet Bond → Network Service」结构，并用 `bondmode static` 加入运行时成员。其用途是 VM 网络，不包含 Internet Sharing 到 Wi-Fi 的验收。因此本方案只算**可回滚的 PoC**，不能提前宣称已经可用。

本项目脚本 [stage1_feth_bond_source.sh](tools/stage1_feth_bond_source.sh) 用系统的 `networksetup` 和 `ifconfig` 实施同样的最小结构：`feth80`/`feth81`、`bond0`、`Translator Local Source`，地址为 `10.10.10.1/32`。脚本不修改 `lo0`、Clash、TUN、DNS、pf、NAT 或互联网共享；配置后逐项验证来源、回环地址和默认路由，失败则清理它拥有的对象。**第三次 `--apply` 已通过来源检查**：`bond0` 处于 active，持有 `10.10.10.1`；`127.0.0.1`、默认路由 `en0` 保持正常；通过当前网络访问 Apple 返回 HTTP 200。macOS 创建 Bond 时自动生成名为 `Translator Local Source Configuration` 的 DHCP 服务，而脚本还创建了所需的 `Translator Local Source` 手动地址服务。现有配置需运行一次 `prune --apply` 移除额外 DHCP 服务；脚本已修订，后续新建时会自动清理。**尚未测试 Internet Sharing → Android。**

### 操作顺序

在 Mac 本机终端操作，先保持互联网共享关闭。开启热点会让 Mac 退出当前 Wi-Fi，届时 Clash 的 TUN 可能仍运行，但没有外网出口，代理自然无法联网；关闭共享并重新连接 Wi-Fi 后再验收代理恢复。准备来源的阶段则不应改变现有默认路由，若 Clash 连通性变差就先清理，不继续开热点。

```sh
cd /Users/atria/coding/translator
bash tools/stage1_feth_bond_source.sh status
bash tools/stage1_feth_bond_source.sh setup
bash tools/stage1_feth_bond_source.sh setup --apply
bash tools/stage1_feth_bond_source.sh status
```

当前这次已成功 `setup`，无需重复。先在本机终端运行 `bash tools/stage1_feth_bond_source.sh prune --apply`，再用 `status` 确认 `auto_dhcp_service=absent`。`prune` 只移除这个 Bond 上多出的自动 DHCP 服务，不改手动地址服务。

`setup --apply` 成功时仍未开启共享。先确认普通上网和 Clash TUN 可用。然后在另一个 Mac 本机终端启动：

```sh
/usr/bin/python3 tools/stage1_health_server.py --bind 10.10.10.1 --port 8765
```

由用户在「系统设置 → 通用 → 共享 → 互联网共享」中选择来源 **Translator Local Source**、目标 **Wi-Fi**，配置热点并开启；所有手机操作由用户完成。Android 连上该热点后，在手机浏览器打开 `http://10.10.10.1:8765/health`。只有手机显示 `status: ok`，且 Mac 终端出现来自客户端的 HTTP 200，才认为链路打通。随后可在 Mac 运行 `bash tools/stage4_run.sh --bind 10.10.10.1 --port 8766` 并在手机 App 验收。互联网共享界面若没有这个来源、热点不广播、或手机无法访问，记录具体现象并停止，不改 NAT/pf。

恢复时先在系统设置关闭互联网共享，再在 Mac 本机终端运行：

```sh
bash tools/stage1_feth_bond_source.sh teardown --apply
bash tools/stage1_feth_bond_source.sh status
```

预期 `feth80`、`feth81`、`bond0` 与该服务都消失，`loopback_127=present`。如果清理失败，脚本保留 `.state/feth-bond-source.state` 以便再试，不会自行修改其他网络服务。

## 目标与状态（2026-09-29）

目标仍是 **Mac 发 Wi-Fi、Android 只作 Wi-Fi 客户端**，全部语音识别和翻译在 Mac 本地完成。旧方案让持久 `lo0` 网络服务承载 `10.10.10.1`，重启后曾使 `127.0.0.1` 消失，因此已经停用，不得重新启用。用户重启后已验证旧服务仍停用，`127.0.0.1` 存在。

本机有独立的 `Thunderbolt Bridge` 网络服务，设备是 `bridge0`，原本 DHCP、无连接和 IPv4 地址。曾试验只在这个服务上设置 `10.10.10.1/32`，把它选作 macOS Internet Sharing 来源，Wi-Fi 作为目标。用户运行 `setup --apply` 后，脚本的地址/路由/回环联合验证未通过，自动把 Thunderbolt Bridge 恢复为 DHCP；随后只读核查确认 `bridge_ip=absent`、`loopback_127=present`、默认路由仍为 `en0`、Internet Sharing 关闭。脚本当时没有逐项打印失败条件，因此只能判断这个候选**未通过配置验证**，不能断言究竟哪一项先失败。不要重复运行本节试验步骤，待新方案另行验证。

Apple 的[互联网共享设置说明](https://support.apple.com/en-au/guide/mac-help/-mchlp1540/mac)要求选择来源和目标端口；该文档举的是有实际互联网连接的以太网来源，并未保证本项目的离线来源可用。已克隆的 [offline-internet-sharing](references/offline-internet-sharing/README.md) 只证明有人用 `lo0` 做过离线热点，不可直接套用；本机已有实际故障反例。

## 历史试验步骤（已失败，请勿重复）

以下是当时准备的操作记录，现已停止此方案。开启热点会断开 Mac 当前 Wi-Fi，可能中断远程协作。手机操作全由用户完成，不用视觉或 ADB 操作手机。

1. 只读预检和干运行：

   ```sh
   cd /Users/atria/coding/translator
   bash tools/stage1_bridge_source.sh status
   bash tools/stage1_bridge_source.sh setup
   ```

2. 若预检通过，应用桥接来源地址：

   ```sh
   bash tools/stage1_bridge_source.sh setup --apply
   bash tools/stage1_bridge_source.sh status
   ```

   脚本验证默认路由仍为 `en0`、`127.0.0.1` 仍在、`bridge0` 有 `10.10.10.1`。验证失败时它会把 `Thunderbolt Bridge` 恢复为 DHCP。此时互联网共享仍为关闭。

3. 在本机终端启动最小健康服务：

   ```sh
   /usr/bin/python3 tools/stage1_health_server.py --bind 10.10.10.1 --port 8765
   ```

   然后由用户在 macOS「系统设置 → 通用 → 共享 → 互联网共享」中选择 **来源 Thunderbolt Bridge、目标 Wi-Fi**，设置热点名称和密码并开启。若来源或目标列表没有相应选项，或共享无法开启，停止试验，不改 NAT/pf。

4. 由用户让 Android 加入该热点，并在手机浏览器打开 `http://10.10.10.1:8765/health`。只有手机看到 `status: ok` 且 Mac 终端日志出现来自热点客户端的 HTTP 200，才认为链路可用。手机移动数据可由用户关闭以验收零蜂窝用量；Android App 的请求本身绑定到已验证 Wi-Fi，不会回退蜂窝。

5. 健康检查通过后，Mac 另一个本地终端运行 `bash tools/stage4_run.sh --bind 10.10.10.1 --port 8766`。用户在手机上打开已安装的新版 App，按「我说」或「对方说」录音，核对原文、译文和编辑后重译。`Hy-MT2 7B` 是默认翻译模型。

## 恢复

先在 Mac 系统设置中**关闭互联网共享**，然后在本机终端运行：

```sh
cd /Users/atria/coding/translator
bash tools/stage1_bridge_source.sh teardown --apply
bash tools/stage1_bridge_source.sh status
bash tools/stage1_ap_anchor.sh status
```

应看到 `Thunderbolt Bridge` 回到 DHCP、`bridge_ip=absent`、`loopback_127=present`、旧 Anchor `enabled=no`。若共享无法关闭或脚本拒绝恢复，保持 Mac 在本机可操作状态并检查实际配置；不要运行 `references/offline-internet-sharing` 的清理脚本。

## 若此候选不成立

记录 `setup --apply` 的逐项失败信息，或共享界面/手机验收的实际结果，再决定下一条**无需外部设备**的连接链路。用户已排除外置路由器或第二条网络，不再以它们作为本项目后备方案。现有桥接来源试验已失败，不应重复。

## 社区方案复查（桥接试验失败后）

- [Arthur Brugière 的 2026 年实测](https://arthurbrugiere.fr/blog/2026/05/macbook-air-access-point/)：无外部连接时，选 Thunderbolt 作共享来源，macOS 设置界面可显示启用但不广播热点；作者最后仍用 `lo0` 绕过。这与本机未连线 `bridge0` 候选失败方向一致，但不是同机同版本复现。
- [Luminet](https://github.com/officialbrandonsandoval-source/luminet) 提供 Internet Sharing 的配置预览、状态和恢复包装；其本地离线来源仍列为 loopback 模式脚手架/验证指南，不能解决本机的 `lo0` 故障。
- macOS 的 `feth` 虚拟以太网对是当前 PoC。[TetherKit](https://github.com/XiaoMiku01/TetherKit) 验证其接口功能，但其原生 `feth` 不是可直接选择的普通网络服务；[ThruRNDIS](https://github.com/Afcoo/ThruRNDIS) 的 Bond 包装提供了更具体的网络配置复用依据。两者均未证明本机的离线 Wi-Fi 热点可用。

结论：当前未找到经社区在 macOS 26 上完整验证、可替代 `lo0` 的**纯软件 Mac 离线热点**项目。`feth` + Bond 是下一项受控实测；旧 `lo0` 服务保持停用。
