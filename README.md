# DualFlow

DualFlow 是面向这台 Windows 电脑的双网白名单分流与流量账本工具。它把用户明确选择的高流量、无需代理的业务送到校园以太网，其余流量继续由 Biuuu 经手机热点代理。

> 当前状态：DualFlow 0.6.0 候选已完成代码、QML、自动测试、真实覆写写入和 onedir 构建。用户已于2026-08-27手动重载规则；Codex/ChatGPT保持经Biuuu与WLAN代理，Bilibili、微信、网易UU远程、三角洲行动、WeGame和ACE反作弊已命中校园DIRECT策略。断网fail-closed、临时回退及其余软件仍待逐项验收，根 `VERSION` 暂时保持 `0.5.0`。

## 路由模型

```text
明确白名单
    → DUALFLOW-CAMPUS-POLICY
    → DUALFLOW-CAMPUS-DIRECT
    → 以太网 3
    → 校园网

其余流量
    → MATCH,Biuuu
    → 保持现有 WLAN 物理出口
    → 手机热点代理
```

DualFlow 不使用 `GEOIP,CN`、`GEOSITE,cn` 或“所有国内流量直连”。它保留现有 Biuuu 覆写中的 `interface-name: WLAN` 与 `tun.auto-detect-interface: false`，只为校园白名单创建独立 DIRECT 出站。

不要为 `mihomo.exe` 创建“禁止以太网 3”的通用防火墙规则：TUN 模式下白名单 DIRECT socket 同样由 Mihomo 创建，该规则会把校园白名单一起阻断。

## 主要功能

- PySide6 + Qt Quick/QML 现代托盘界面：概览、流量、规则、提醒、设置。
- 目录递归规则、精确 EXE 规则、域名后缀规则和本地 GEOSITE 预设。
- SQLite 永久流量账本：
  - 会话7天；
  - 分钟30天；
  - 小时1年；
  - 每日聚合永久保留。
- 高耗提醒：
  - 同一进程/域名持续至少1 MiB/s达60秒；或
  - 当天累计至少200 MiB。
- 高耗提醒只建议、不自动加规则、不阻断流量；IP-only目标不自动生成CIDR。
- 高耗提醒保留处理历史；永久忽略和有效/到期的24小时忽略可从历史页恢复，已加入白名单需到规则页管理。
- 待处理提醒每5秒读取最新证据；同一候选继续产生流量时更新速率、今日累计、最近观察域名和更新时间，但不会重复弹出当天通知。
- 运行规则只在启动或用户点击“检测运行态”时读取；后台每秒连接采集继续用于账本、提醒、回退与断线状态，不重复读取完整规则表。
- 概览在最小窗口内固定一屏；流量、规则和设置使用单一页面级滚动，动态列表随内容增长。
- 流量页提供三种真实数据图：平均吞吐、区间用量和累计用量；校园网、手机热点代理与临时回退可独立显隐。
- 图表按真实时间定位，Y轴显示IEC单位并按当前可见曲线自动缩放；鼠标与键盘tooltip显示时间桶、合计、下载和上传。
- 以太网断开时，用户可显式将全部白名单临时切到手机代理：
  - 5/15/30分钟，自定义最多60分钟；
  - 100/300/500 MiB，自定义最多2 GiB；
  - 到期、超量、以太网恢复或退出时自动恢复校园DIRECT。
- 登录自动启动；不再使用最高权限计划任务。

## 流量图口径

- `平均吞吐`：时间桶内上传与下载字节数除以该桶实际覆盖秒数；当前未结束桶不会错误除以完整桶宽。
- `区间用量`：每个5分钟、1小时或自然日桶内实际记录的上传、下载与合计字节数。
- `累计用量`：从所选范围起点的0值开始，分别对校园网、手机热点代理和临时回退做前缀累加。
- `今日 / 7天 / 30天`：分别查询分钟、小时和日账本，目标图表桶为5分钟、1小时和1个本地自然日。
- 图例只控制图表曲线；“排行出口”控制下方应用/域名排行。隐藏高值曲线后，Y轴会按剩余可见曲线重新计算。

图表交互与统计口径参考了[MetaCubeXD](https://github.com/MetaCubeX/metacubexd)、[Yacd-meta](https://github.com/MetaCubeX/Yacd-meta)、[Clash Verge Rev](https://github.com/clash-verge-rev/clash-verge-rev)和[mihomo-traffic-ledger](https://github.com/severin-ye/mihomo-traffic-ledger)的公开实现，但未引入它们的前端运行时或复制源码。

## 内置预设

首次启动根据真实安装路径逐项确认。当前机器默认选择：

- Bilibili：本地 `GEOSITE,bilibili` 完整分类；
- Steam：`D:\APPSteam`、`F:\SteamLibrary`、`G:\SteamLibrary`；
- WeGame、英雄联盟、Delta Force、AntiCheatExpert；
- 抖音、微信、QQ、网易UU远程、迅雷、百度网盘；
- Windows Update / Delivery Optimization 官方端点。
- 贵州大学图书馆期刊导航：来自 [数据库导航页](https://wisdom.chaoxing.com/newwisdom/doordatabase/database.html?pageId=1528542&wfwfid=125666) 的 2026-09-12 快照，包含 66 个导航主机并展开为 86 个期刊/数据库域名后缀（含已观察到的 Elsevier 登录运行时域名）；该预设默认关闭，启用后同时生成校园 DIRECT 域名规则和经 Biuuu 解析的定向 DNS。

来源与提取口径见 [GZU_LIBRARY_NAVIGATION.md](GZU_LIBRARY_NAVIGATION.md)。

爱奇艺、优酷、快手、斗鱼、虎牙和芒果TV作为默认关闭的可选网站预设。

期刊导航预设只提取导航 API 中包含“期刊”的数据库入口，去掉 IP-only 条目和 URL 查询参数，不把整个 `microsoft.com`、通用 CDN 或共享进程加入白名单。域名规则负责将实际 HTTPS 连接送到以太网 3；定向 DNS 只用于避免校园直连场景下的解析超时，DNS 查询仍经过 Biuuu/WLAN，不会把校园白名单连接改成代理。

Windows Update 不按 `svchost.exe` 分流，只使用 Microsoft 官方域名。本轮按用户要求不做真实更新下载验收，因此不能声称它已经现场命中校园出口。

## 手动生效流程

DualFlow 的“应用规则”只写自己的 Biuuu 覆写和设置，不自动改变 Biuuu 运行态。

1. 打开 DualFlow，进入“规则”页，逐项确认预设及自定义目录/程序/域名。
2. 点击“应用规则”。状态将变成“等待手动重载”。
3. 在 Biuuu 中关闭再开启一次虚拟网卡/TUN。
4. 手动切换到“规则模式”，保持系统代理与TUN开启。
5. 回到 DualFlow点击“检测运行态”；只有运行规则表中存在校园策略且末尾为 `MATCH,Biuuu` 时才显示已生效。

当前磁盘覆写已生成并完成首次手动重载；规则模式、TUN和系统代理均已保持开启。

## 安装、运行与构建

开发运行：

```powershell
.\launch_gui.bat
```

完整测试：

```powershell
.\Run-Tests.ps1
```

生成 Windows onedir：

```powershell
.\build_windows.bat
```

输出：

```text
dist\DualFlow\DualFlow.exe
```

安装当前 onedir：

```powershell
.\Install.ps1
```

卸载并保留账本：

```powershell
.\Uninstall.ps1 -KeepData
```

## 数据与配置位置

```text
%LOCALAPPDATA%\DualFlow\
├── settings.json
├── traffic.db
├── traffic.db-wal
├── traffic.db-shm
└── backups\
```

托管覆写继续复用旧 ID：

```text
%APPDATA%\Biuuu\override\4c12c9dbae26423dad78c1ef6aef596b.yaml
```

流量账本只保存进程路径、域名/IP、路由、代理链和字节数，不保存URL正文、包内容、Cookie或认证信息。

## 安全边界

- 不拨号、不连接/断开网卡、不自动连接热点、不写Windows路由。
- 不修改Biuuu订阅、节点或加密配置。
- 不自动重启Biuuu，不自动切模式、系统代理或TUN。
- 白名单默认校园 fail-closed；代理默认热点 fail-closed。
- 临时回退必须由用户显式启动，且有时间或流量硬上限。
- 卸载只移除同一 override ID 和 DualFlow 自己的启动项/快捷方式；外部覆写保留。

## 许可证状态

本仓库当前公开可见，但尚未选择项目自身的开源许可证。除第三方组件各自许可证明确授予的权利外，公开访问不代表授予复制、修改或再分发 DualFlow 源码的许可。

## 验证状态

已完成：

- Python自动测试；
- QML五页offscreen加载；
- Windows原生中文/布局抓图；
- 当前Mihomo命名管道只读采集；
- 配置原子写入、并发门禁和备份；
- PyInstaller onedir构建。

已完成的真实运行验收：

- Codex/ChatGPT连接命中 `MATCH,Biuuu`，代理节点物理连接保持使用WLAN手机热点；
- Bilibili域名命中 `GEOSITE,bilibili` 与校园DIRECT策略链；
- 微信和网易UU远程进程规则命中校园DIRECT，Windows外连源地址为以太网3；
- 三角洲行动、WeGame和ACE反作弊的TCP连接完成TUN内外侧关联，Mihomo物理源地址为以太网3；游戏UDP持续命中校园DIRECT，但Windows标准UDP端点接口不提供同等级的远端物理源关联；
- Biuuu运行规则包含校园策略组和最终 `MATCH,Biuuu`。

仍待执行：

- Bilibili持续播放时的DIRECT物理源地址关联；
- Steam、抖音、QQ、迅雷和百度网盘实际命中以太网3；
- WLAN/以太网断开时的双向fail-closed；
- 时间/流量临时回退的真实连接撤销；
- Windows Update现场行为（按用户决定可继续保持未验证）。
