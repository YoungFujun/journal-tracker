# Journal RSS Tracker

每周自动追踪经济学、金融学、经济史等领域期刊的最新文章，通过邮件发送摘要。
完全运行在 GitHub Actions 上，**免费、无需服务器、无需本地运行**。

---

## 功能

- 覆盖 16 个主流期刊（见下表），每周一北京时间 09:00 自动运行
- 通常推送过去 **21 天**内发表且尚未发送的文章；Crossref 请求连续失败后自动扩大查询窗口，尽量补偿漏抓。RSS 仅能覆盖其 feed 保留的内容
- 邮件标题包含期号（第1期、第2期……），自动按发送日期递增计算
- 邮件包含：文章标题（可点击跳转）、作者、发布日期、摘要（通过 OpenAlex API 补充；ScienceDirect 期刊 RSS 不提供摘要，仅显示标题与作者）
- 邮件内每个期刊分两组展示：有摘要文章排前（摘要置于灰色框内），无摘要文章排后并附提示
- 支持多收件人
- 内置统一数据源监控：近期文章与正式卷期分别计数，连续两次定时周报失败向管理员告警；45 天无可观察新内容提示核查

**已收录期刊**

| 领域 | 期刊 |
|------|------|
| 综合经济学 | The Quarterly Journal of Economics · Journal of Political Economy · The Review of Economic Studies · Econometrica · American Economic Review |
| 劳动/发展/公共 | Journal of Labor Economics · Journal of Development Economics · Journal of Public Economics · The Economic Journal · Journal of Population Economics · The Review of Economics and Statistics |
| 中国经济 | China Economic Review |
| 金融 | Journal of Financial Economics · The Journal of Finance · Review of Financial Studies |
| 经济史 | The Journal of Economic History |

---

## 脚本说明

| 文件 | 说明 | 期刊数 |
|------|------|--------|
| `run_all_trackers.py` | **统一入口**，每周正式运行时复用各期刊数据请求及摘要查询，再依次调度主程序和各定制版本 | - |
| `top5_tracker.py` | **公共模块**，负责五大刊（AER、QJE、JPE、Econometrica、REStud）的近期新文章抓取与最新一期目录抓取 | 5 |
| `tracker_core.py` | **核心执行器**，包含所有公共逻辑（抓取、摘要补充、HTML 渲染、发信、状态持久化） | - |
| `journal_tracker.py` | **主程序**，覆盖经济/金融/经济史等领域期刊，并消费公共五大刊内容 | 16 |

仓库中还包含若干个人定制版本（`xu.py`、`huang.py`、`tan.py`、`yin.py`），各自针对不同期刊范围和收件人，与主程序独立运行、互不干扰。

日常周报由 `run_all_trackers.py` 统一调度。所有相同 RSS URL、Crossref ISSN/查询及摘要 DOI 在同一轮运行中复用请求结果，分别对照各脚本独立的缓存，不合并收件人。

---

## 更新记录

- **2026-12-28**：统一网络请求、Crossref 限流重试和分页；修复 EJ 来源、五大刊目录回退及卷期倒退；新增统一数据源监控、失败补偿窗口与只读历史审计模式。

- **2026-10-06**：修复 10/5 定时简报因 163 邮箱 SMTP 授权码失效导致 workflow 崩溃、commit/push 被跳过的问题；更新授权码并重跑验证恢复正常；`tmp/`（本地调试脚本目录）加入 `.gitignore`。
- **2026-07-28**：修复 `feedparser.parse()` 无 timeout 导致 workflow 挂起的问题；在 `run_all_trackers.py` 入口添加 `socket.setdefaulttimeout(30)`，统一限制所有 socket 操作上限。
- **2026-06-09**：`huang.py` 新增 Journal of Economic Theory（Elsevier ScienceDirect RSS），来源从 19 个扩展至 20 个。
- **2026-06-03**：修复三处 bug：Top5 期刊抓取失败时不再向所有脚本重复触发告警邮件；`previously_sent` 检查改为预计算集合查询，消除误判风险；Top5 CrossRef 文章补全 `date_display` 字段，2 段日期正确显示为"June 2026"。`huang.py` 暂停追踪 7 个非经济学期刊，来源从 26 个收窄至 19 个。
- **2026-05-25**：摘要补充失败时输出原因到 Actions 日志（OpenAlex / Semantic Scholar 分别标记），便于排查个别文章摘要缺失。
- **2026-05-04**：重构内部结构，将所有公共逻辑抽取到 `tracker_core.py`，各预设脚本改为薄包装（只保留期刊列表和配置），新增 `--preview` 本地预览模式（全量抓取，生成 HTML，不发信）。修正 Top 5 最新一期目录识别：AER、QJE、REStud 改为官网当前期页面优先、CrossRef 回退。
- **2026-04-27**：新增最新一期目录追加功能（五大刊发布新一期时，在邮件末尾附上完整目录，注明哪些文章曾在此前邮件中出现）；新增 Semantic Scholar API 作为摘要补充备选源（OpenAlex 未覆盖时自动回退）；邮件抬头新增"X 本期刊发布了最新一期目录"提示；后续又将五大刊的新文章与目录抓取抽为公共步骤，每次运行只抓一次，再分别对照各脚本缓存。
- **2026-04-20**：重做邮件正文版式（白底目录风格，去掉横幅和摘要框背景，期刊分区标题加粗线，文章条目去掉序号和分割线）；修正 HTML 标签裸露问题；去掉顶部抬头区的浅色分割线。
- **2026-04-20**：修正 PNAS RSS 卷期元数据误判为摘要的问题。
- **2026-04-20**：将缓存和失败计数 JSON 移入 `state/`，减少根目录文件数量。
- **2026-04-13**：抓取窗口扩展为 21 天；OUP、AJS、SMR 等静态或失效 RSS 迁到 CrossRef；修复 Wiley 链接去重问题。
- **2026-04-07**：摘要补充改为 OpenAlex DOI 精确查询；邮件按有摘要/无摘要分组展示；补充 ScienceDirect 特殊处理。
- **2026-03-30**：新增附加预设、手动运行开关、期号标题、RSS 失败告警和缓存自动提交。

完整维护记录见 [CHANGELOG.md](CHANGELOG.md)。

---

## 快速开始（Fork 后 5 分钟完成部署）

### 第一步：Fork 本仓库

点击右上角 **Fork**，将仓库复制到你的 GitHub 账户下。

### 第二步：准备 163 邮箱 SMTP 授权码

1. 登录 [mail.163.com](https://mail.163.com)
2. 进入 **设置 → POP3/SMTP/IMAP**
3. 开启「IMAP/SMTP 服务」，按提示发短信验证
4. 获得 **16 位授权码**（不是登录密码，妥善保存）

### 第三步：配置 GitHub Secrets

进入你的 Fork 仓库 → **Settings → Secrets and variables → Actions → New repository secret**，添加以下 Secret：

| Secret 名称 | 填写内容 | 必填 |
|---|---|---|
| `EMAIL_SENDER` | 163 邮箱地址，如 `yourname@163.com` | 是 |
| `EMAIL_PASSWORD` | 第二步获得的 SMTP 授权码 | 是 |
| `EMAIL_RECIPIENT` | 主程序收件地址，多地址用英文逗号分隔 | 是 |
| `EMAIL_ALERT` | 数据源告警收件地址 | 启用告警功能时 |
| `CROSSREF_MAILTO` | 可联系的真实邮箱；未配置时使用 `EMAIL_SENDER` | 否 |

### 第四步：手动触发一次测试

进入仓库 → **Actions → Weekly Journal Digest → Run workflow**

弹出面板中可勾选要运行的脚本。**首次只勾选 `run_main`**，点击 **Run workflow** 触发。约 30 秒后检查邮箱（注意垃圾邮件文件夹）。收到邮件即部署成功。

> 面板中其余勾选项对应仓库内的个人定制版本脚本，外部用户取消勾选即可，不影响主程序运行。

---

## 自定义期刊列表

打开 `journal_tracker.py`，找到 `JOURNALS` 列表：

```python
JOURNALS = [
    ("期刊名称", "RSS feed URL"),
    ...
]
```

- **删除**：直接删除对应行
- **新增**：添加一行 `("期刊名", "RSS URL")`

大多数期刊可在出版社网站找到 RSS 链接：
- **Elsevier (ScienceDirect)**：`https://rss.sciencedirect.com/publication/science/{ISSN（去掉连字符）}`
- **Wiley**：`https://onlinelibrary.wiley.com/feed/{eISSN（去掉连字符）}/most-recent`
- **Oxford (OUP)**：OUP RSS 为静态当期 feed，**建议直接用 CrossRef**，不用 RSS

对于没有公开 RSS、或 RSS 存在以下问题的期刊，本项目使用 [CrossRef API](https://api.crossref.org) 作为数据来源：

- **无 RSS**（如 AER）
- **OUP 期刊**（QJE、RES、RFS 等）：OUP RSS 是静态当期 feed，季刊/双月刊的间隔期内文章日期不更新，任何时间窗口都无法覆盖
- **Chicago etoc 双月刊以上**（如 AJS）：同类静态 feed 问题，且 advance access 文章不出现在 RSS
- **RSS 已失效**（如 SMR，Sage 平台某些期刊停止更新 RSS）

在 `CROSSREF_JOURNALS` 列表中填写期刊名和 ISSN 即可：

```python
CROSSREF_JOURNALS = [
    ("期刊名称", "ISSN（带连字符）"),
    ...
]
```

新增期刊时，建议先用 CrossRef API 确认 ISSN 正确（能查到近期文章）。不确定应用 RSS 还是 CrossRef 时，优先选 CrossRef（数据更可靠，不受 feed 格式影响）。

**本地预览（不发信）：** 修改期刊列表后，可在本地用 `--preview` 模式验证效果：

```bash
python journal_tracker.py --preview
```

这会执行完整抓取流程，将邮件正文渲染为 `preview_journal_tracker.html`，在浏览器中打开即可预览。不发送邮件，不更新缓存。附加预设同理（如 `python yin.py --preview`）。

---

## 修改运行时间

默认每周一 UTC 01:00（北京/东京时间 09:00）自动运行。
如需修改，编辑 `.github/workflows/weekly_digest.yml` 中的 cron 表达式：

```yaml
- cron: "0 1 * * 1"   # 分 时 日 月 周（1=周一）
```

---

## 数据源监控与历史补抓

- Crossref 请求使用统一客户端，每次请求起点间隔至少 1.2 秒，HTTP 429/临时错误/超时按 5、15、30 秒退避重试，优先遵守 Retry-After；如服务要求等待超过 120 秒，本轮停止尝试。通过 `CROSSREF_MAILTO`（可选 Secret，默认用已配置的 `EMAIL_SENDER`）提供真实联系方式，不在日志打印联系邮箱。
- `state/source_health.json` 独立记录来源状态、最近尝试、成功时间、观测日期及连续失败周数。一次定时运行的相同源只计一次；连续两周失败触发集中告警，持续失败每周提醒，恢复后清零。45 天无可观测新内容提示人工核实，不等于失败。旧 `fail_counts_*.json` 保留作历史记录，不再作为告警依据。
- The Economic Journal 已迁移至 Crossref（ISSN 0013-0133）。五大刊目录对 AER/QJE/REStud 采用官网优先、Crossref 刊期日期分页回退；已有卷期不会倒退。Crossref 返回不完整或接口受限时仍需人工核验。
- 邮件发送成功后再保存 seen、卷期状态与简报；同一天再次正式发送时保留原简报，补充版以时间戳区分。

### 安全预览历史补抓

Actions → Weekly Journal Digest → Run workflow → 勾选 `audit_only`，会忽略正式发送和测试发信选项，对五套预设使用现有 seen 缓存增量核对，生成 `journal-audit-preview` artifact（HTML 和 JSON）。不发送邮件、不写入 state、不改历史简报；摘要预览仅使用抓取时已有的摘要，以减少第三方请求。可在本地执行：

```bash
python run_all_trackers.py --audit
```

本次维护历史查询窗口：REStat 自 2026-10-17、AEJ: Applied Economics 自 2026-10-02、EJ 自 2026-03-30，其他来源从 2026-11-01（或更早的未覆盖日期）。另单独核对 REStud 93/4–93/6 目录。RSS feed 可能未保留全部旧刊内容；审计错误必须查看源报告，成功预览不意味着每个来源均成功或所有历史记录齐全。补充发送须另行确认。

---

## 工作原理

1. GitHub Actions 按计划触发 `run_all_trackers.py`
2. 统一抓取一次五大刊（AER、QJE、JPE、Econometrica、REStud）的近期新文章和最新一期目录；其中 AER、QJE、REStud 的目录判断优先参考官网当前期页面，CrossRef 作为回退
3. 各预设按订阅范围调用公共客户端，复用同一来源的 RSS/Crossref 数据
4. 各脚本将公共五大刊内容与自己的缓存文件对照，筛出本周新增文章，并判断最新一期目录中哪些文章此前已经推送过
5. 通过 OpenAlex API（DOI 精确查询）为缺少摘要的文章补充摘要；OpenAlex 未覆盖时回退至 Semantic Scholar API；ScienceDirect 期刊跳过（RSS 无公开 DOI）
6. 若检测到五大刊有新一期目录，则在邮件末尾追加完整目录，并注明哪些文章曾在此前邮件中出现
7. 将新文章整理成 HTML 邮件（有摘要/无摘要分组展示），通过 163 SMTP 发送
8. 更新缓存并提交回仓库，确保下次运行不重复

---

## 常见问题

**Q：收不到邮件？**
先检查垃圾邮件文件夹；再确认 163 SMTP 授权码正确（不是登录密码）；163 SMTP 服务有时会因长期未使用而自动关闭，需重新开启。

**Q：某个期刊一直没有更新？**
在 Actions 日志中查看该期刊是否显示 `ERROR`。若是，表明 RSS 地址已失效，需更新 URL。配置 `EMAIL_ALERT` Secret 后，连续两次定时周报抓取失败会收到集中告警；请核对具体错误类型。

**Q：如何只保留自己关注的期刊？**
直接编辑 `journal_tracker.py`，删除不需要的行后提交即可。

**Q：如何创建自己的定制版本？**
复制 `journal_tracker.py`，修改顶部的 `JOURNALS`、`CROSSREF_JOURNALS` 和 `CONFIG`（`script_name`、`env_recipient`、`start_date`），再把新脚本接入 `run_all_trackers.py` 和 `weekly_digest.yml` 的输入开关即可。所有抓取和发信逻辑由 `tracker_core.py` 自动处理，不需要改动。
