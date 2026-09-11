# 贵州大学图书馆期刊导航来源

DualFlow 的“贵州大学图书馆期刊导航”预设来自贵州大学数据库导航页的公开导航数据：

<https://wisdom.chaoxing.com/newwisdom/doordatabase/database.html?pageId=1528542&wfwfid=125666>

## 2026-09-12 快照

- 导航接口返回 100 条顶层记录，包含 44 条子库记录。
- 其中 81 条记录的内容类型包含“期刊”，包括中文期刊、外文期刊和同时提供期刊的综合数据库。
- 从这些记录的 `openUrl`、`url`、`officialUrl`、`jxurl`、`carsiUrl` 和 `proxyUrl` 提取主机名。
- 去掉 URL 查询参数、重复主机名和 IP-only 入口后，得到 66 个导航主机；对其中的 `www.*` 主机同时展开根域名，并加入已观察到的 Elsevier 登录运行时根域名后，生成 86 个域名后缀规则。
- 具体源主机由 `dualflow.presets.GZU_LIBRARY_NAV_HOSTS` 管理，运行时补充域名由 `dualflow.presets.GZU_LIBRARY_PUBLISHER_RUNTIME_DOMAINS` 管理，最终规则列表由 `dualflow.presets.GZU_LIBRARY_JOURNAL_DOMAINS` 管理。

启用该预设后，域名连接进入 `DUALFLOW-CAMPUS-POLICY`，由绑定“以太网 3”的校园 DIRECT 出站建立；同一批域名的 DNS 查询使用经 Biuuu 的定向 DoH，以避免校园直连场景下的 DNS 超时。DNS 查询路径不会改变应用连接的出站规则，也不会把代理连接改到以太网 3。

该快照是导航入口的可追溯起点，不保证每个出版社页面运行时加载的所有 CDN、登录、验证码或全文下载主机都包含在内。若某个数据库能打开但登录或全文下载仍失败，应根据 Mihomo 连接日志确认实际缺失主机，再添加精确域名；不要扩展为整个 `microsoft.com`、通用 CDN 或共享进程规则。

预设默认关闭。用户启用后点击“应用规则”，DualFlow 只写入托管覆写和设置，并显示“等待手动重载”；随后在 Biuuu 中手动重载，再用期刊入口、机构登录和全文下载分别验证。
