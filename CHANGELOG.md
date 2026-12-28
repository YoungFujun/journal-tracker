# Changelog

## 2026-12-28 — 数据源可靠性维护

- JPopE 的 Springer RSS 持续返回 503；三个订阅预设改为 Crossref（电子 ISSN 1432-1475）主源，保留原 RSS 作为失败时备用。按 DOI 去重，备用 RSS 成功不清除历史待补抓窗口；两个来源均失败才计一次失败。 专项实网验证（Actions #9，2026-12-28）：26 项回归测试通过；Crossref 成功返回自 11 月 1 日以来 10 条文章记录，最新发表日期 12 月 11 日，三个相关订阅预设均无遗漏文章，无需重复补发。

- 对 Crossref 使用统一请求客户端，1.2 秒间隔、有限退避重试、真实联系邮箱、分页及同次运行缓存；遵循 Crossref 2026 年新版游标限制，取消服务端排序并在本地排序；RSS 同样验证 HTTP 状态和可解析的 feed，摘要结果按 DOI 复用。
- EJ 从旧 Wiley RSS 迁至 Crossref（0013-0133）；Crossref 文章展示优先使用 online publication date。Top5 卷期官网优先、Crossref 按印刷刊期日期分页回退；修正 REStud 跨年归档和卷期倒退。
- 按来源（近期文章/正式卷期）统一记录状态，连续两次定时周报失败告警；成功但 45 天无可观察更新时独立提示。失败后自动补偿查询窗口，首次连续失败也保留覆盖起点；邮件发送成功后再更新已发送状态。
- 新增 `--audit` / Actions `audit_only` 只读增量预览：检查 REStat、AEJ Applied、EJ 和其他数据源历史更新，另核对 REStud 第 93 卷第 4–6 期。不发信，不写状态与历史简报，预览由 Actions artifact 提供。
- 新增回归测试与独立验证工作流。旧失败计数、订阅范围、收件地址、正式周报时间不变。
- 2026-12-28 实网验证（Actions #3）：16 项测试通过；全部 Crossref 近期与卷期查询成功，REStat 查得 10 篇未发文章、EJ 查得 116 篇、AEJ Applied 查得 13 篇；REStud 93/4–6 三期分别查得 20、18、18 条目录记录（含已推送文章）。Journal of Population Economics RSS 仍返回 503，Journal of Human Resources RSS 仍返回 429，后续继续监测；只读审计未发送邮件、未改写已发送状态。
- 增加 2026-12-28 专项历史补发流程：各订阅预设按 DOI/已发送记录去重，补齐遗漏卷期，主题注明历史补发；发信成功才更新状态并另存 `*-supplement.html`，独立完成标记防止重复补发。常规周报不变。


本文件记录项目的主要维护变更。自动运行产生的缓存更新（`seen_*.json`、`fail_counts_*.json`）不单独列入。

## 2026-10-06

### 修复 10/5 定时简报因 SMTP 授权码失效而失败

10 月 5 日的定时简报运行时，`tracker_core.py` 发信触发 `smtplib.SMTPAuthenticationError: (535, authentication failed)`，导致 `run_all_trackers.py` 未捕获异常直接崩溃，后续 commit/push 步骤被跳过。根本原因：163 邮箱的 SMTP 授权码（`EMAIL_PASSWORD`）失效。

修复：重新生成授权码并更新 GitHub Secret，重跑失败的 workflow run 验证恢复正常。另将本地调试脚本目录 `tmp/` 加入 `.gitignore`（脚本用假凭据本地预览 HTML 输出，无需同步远端）。

## 2026-07-28

### 修复 feedparser 无 timeout 导致 workflow 挂起

7 月 27 日的定时简报因某个 RSS 服务器无响应而挂起约 78 分钟后失败。根本原因：`tracker_core.py` 和 `top5_tracker.py` 中的 `feedparser.parse()` 调用没有 timeout，若服务器接受 TCP 连接后停止发送数据，进程会无限等待至操作系统 TCP 超时。

修复：在 `run_all_trackers.py` 入口处添加 `socket.setdefaulttimeout(30)`，使所有 socket 操作（包括 feedparser 内部的 urllib 调用）统一受 30 秒上限约束，与代码中其他 `urlopen(timeout=...)` 调用保持一致。

## 2026-06-09

### huang.py 新增 Journal of Economic Theory

将 Journal of Economic Theory（Elsevier，ISSN 0022-0531）加入 `huang.py` 的 `JOURNALS` 列表，使用 ScienceDirect RSS（`https://rss.sciencedirect.com/publication/science/00220531`），与其他 Elsevier 期刊格式一致。追踪来源从 19 个扩展至 20 个。

## 2026-06-03

### 修复三处代码 bug

**Bug 1 — 修复 Top5 期刊失败时触发重复告警邮件（`tracker_core.py`）**

`run_tracker` 原先将 `shared_top5_article_errors`（Top5 公共抓取错误）并入各脚本自己的 `all_errors`，导致 AER/QJE 等期刊连续失败后，五个 tracker 各自计数、各自达到 `FAIL_THRESHOLD`，同一天向 `EMAIL_ALERT` 发出 5 封内容相同的告警邮件。

修复：区分 `own_errors`（本脚本自己负责的 RSS/CrossRef 错误）与 Top5 共享错误，fail_counts 更新和告警触发只使用 `own_errors`。

**Bug 2 — 修复 `previously_sent` 子串检查误判风险与性能问题（`top5_tracker.py`）**

`select_issue_sections` 原先对每篇文章做 `any(doi_lower in s.lower() for s in seen)` 线性扫描（O(n)），`seen` 较大时性能差，且子串匹配可能把 DOI `10.1093/qje/qjab001` 误判为匹配了另一个包含此前缀的不同文章。

修复：在函数入口预计算一次 `seen_lower`（全小写集合）和 `seen_dois`（从 URL 型条目中提取 DOI 的集合），之后每篇文章查询均为 O(1) 集合成员检测。

**Bug 3 — 修复 Top5 CrossRef 文章 `date_display` 缺失（`top5_tracker.py`）**

`fetch_top5_recent_articles` 的 CrossRef 分支未计算 `date_display`，导致 2 段日期（年-月）的文章在邮件中显示为 `"2026-06"` 而非 `"June 2026"`。补充与 `tracker_core.fetch_crossref` 相同的 `date_display` 和 `date_key` 计算逻辑。

### huang 预设：暂停追踪非经济学期刊

将 `huang.py` 中 7 个非经济学来源注释掉，保留原始 URL/ISSN 以便日后恢复：

- 社会学（4 个）：American Sociological Review、Annual Review of Sociology、American Journal of Sociology（CrossRef）、Sociological Methods & Research（CrossRef）
- 政治学（2 个）：American Journal of Political Science、American Political Science Review
- 综合多学科（1 个）：PNAS

追踪来源从 26 个降至 19 个，脚本覆盖范围收窄为经济/金融/经济史。

## 2026-05-25

### 摘要补充失败原因输出到日志

`tracker_core.py` 的 `enrich_abstracts()` 在调用 OpenAlex 和 Semantic Scholar 时，原本对两处网络请求均使用 `except Exception: pass` 静默吞掉异常。结果是某篇文章的摘要补充失败后，函数末尾汇总只会提示「X 篇未能补充」，但无法判断具体原因（超时、API 限流、DOI 找不到、JSON 解析错误等）。

本次改动将两处 `except` 分别改为打印对应 DOI 与异常信息，并标记请求来源（OpenAlex / Semantic Scholar）。控制流不变，邮件渲染与发送行为不变；仅在摘要补充失败时，GitHub Actions 日志会多出一行可定位的失败记录。

## 2026-05-04

### 第二阶段代码整理：抽取公共核心执行器

五个预设脚本（`journal_tracker.py`、`xu.py`、`huang.py`、`tan.py`、`yin.py`）此前各自维护一份完整的抓取、摘要补充、HTML 渲染、发信、状态持久化逻辑，任何一处改动都需要同步修改五次。

本次新增 `tracker_core.py`，将所有公共函数统一收口，五个入口文件改为薄包装——顶部只保留期刊列表和 `TrackerConfig` 配置对象，底部一行 `run_tracker(CONFIG)` 调用。各脚本特有逻辑（`huang` 的 PNAS 作者清洗和摘要元数据过滤、`yin` 的 NBER 过滤与日期解析）通过配置扩展点（`extra_abstract_filter`、`per_entry_transform`）保留在各自文件中。

状态文件路径由 `script_name` 自动生成，与现有文件名完全一致，所有历史缓存（`seen_*.json`、`fail_counts_*.json`、`last_seen_by_journal_*.json`、`last_seen_issues_*.json`）在重构前后无需迁移。

同时新增 `--preview` 本地预览模式：全量抓取，在脚本目录生成 `preview_<script_name>.html`，不发信，不写缓存，用于本地验证邮件格式而不打扰收件人。

新增预设的流程从此改为：复制任意一个入口文件，修改顶部期刊列表和 `CONFIG` 字段，无需理解核心逻辑。

### 第一阶段去身份化整理

公开仓库此前直接暴露了附加脚本的全名拼音命名，以及与之对应的 README、workflow 输入名、状态文件名和 Secret 名说明。这种写法虽然方便内部维护，但对公开仓库来说信息暴露过于直接，外部用户看到后也容易把项目理解成几份私人脚本的并排集合。

本次先完成第一阶段整理，不改抓取和发信逻辑，只做命名与表述收口。四个附加脚本改为 `xu.py`、`huang.py`、`tan.py`、`yin.py`；对应的缓存文件、失败计数文件、期刊水位文件、workflow 手动输入名和 README/CLAUDE 文案一并同步到新短名。公开说明中的“为朋友定制”“个性化子程序”等说法也统一改为“附加预设”或“可选预设”。

同时补了一层 workflow 兼容映射：运行时优先读取新的 `EMAIL_RECIPIENT_XU/HUANG/TAN/YIN`，若仓库里暂时还只有旧 Secret 名，则自动回退到旧值。这样在不强制立即重配 GitHub Secrets 的前提下，周报仍可继续正常发送。

### 修正最新一期目录状态未持久化导致的重复发送

Top 5 的 `Latest Issue Digest` 去重依赖 `state/last_seen_issues_*.json`。此前虽然代码里已经写入这组状态，但远端仓库里并没有现成文件，因此第一次依赖这套逻辑时，系统无法判断“上周的目录是否已经发过”，从而出现目录区块重复发送。

本次运行后，这组状态文件已正式进入远端仓库，并开始随每次自动运行一同更新。之后目录区块的期刊级去重会按这组状态生效，不再依赖临时记忆或手工判断。

### 修正 Top 5 最新一期目录识别

此前 Top 5 的最新一期目录完全依赖 CrossRef 识别卷期号。实际运行中暴露出的问题是：AER 官网已进入新一期时，CrossRef 可能仍停留在上一期。

本次调整后，AER、QJE、REStud 的最新一期目录改为“官网当前期页面优先，CrossRef 回退”。这样当官方站点已更新、但 CrossRef 尚未同步时，邮件仍能识别到真正的最新一期。JPE 与 Econometrica 暂时继续沿用原有来源，因为其官网页面在当前环境下不稳定返回 403，后续若再观察到滞后，再单独补官网抓取。

### 手动补发 AER 最新一期目录

在修复官网优先识别后，手动触发了一次正式 workflow，对所有收件邮箱补发 AER 最新一期目录。该次运行成功结束，并将远端 `last_seen_issues_*.json` 中的 AER 期次从 `116/4` 更新为 `116/5`。这意味着后续自动运行将把 `116/5` 视为已发送状态，不会再次重复补发这一期目录。

## 2026-04-27

### 新增最新一期目录追加功能

五大刊（AER、QJE、JPE、Econometrica、REStu）的文章通常先以 advance access 形式单独上线，在正式归入某期时已超出 21 天抓取窗口，无法被常规流程捕捉。为此新增 `fetch_new_issues()`，在每次运行时通过 CrossRef API 检测上述期刊是否发布了新的卷期号；若检测到新期，则拉取该期全部文章并附在邮件末尾，形成"Latest Issue Digest"板块。

该板块不包含摘要，仅列出文章标题、作者和链接，并注明哪些文章曾在此前的每周邮件中出现（"Previously featured"），哪些是首次呈现（"First appearance"）。

状态通过每个脚本独立的 `state/last_seen_issues_<scriptname>.json` 持久化，记录各期刊上次检测到的卷期号，下次运行时以此判断是否有新期上线。以上改动同步应用于主程序（`journal_tracker.py`）及全部四个附加预设（`xu.py`、`yin.py`、`huang.py`、`tan.py`）。

实现过程中发现 CrossRef API 不支持 `filter=volume:X,issue:Y` 参数组合（返回 HTTP 400）。解决方案：先不带卷期号过滤地拉取近期文章，再在 Python 端按 `volume` 和 `issue` 字段筛选。同时处理了特殊期号（如 `S1`）无法转为整数的边界情况，以及缓存中混合存储纯 DOI 与完整 URL 格式导致 `previously_sent` 判断失效的问题。

邮件抬头新增提示文字，说明本期有几本期刊发布了最新一期目录，便于读者快速了解当周新期信息。

后续维护又将五大刊相关抓取进一步抽为公共步骤。考虑到五大刊对主程序和四个附加预设来说都是共同订阅内容，继续让每个脚本分别请求一次 RSS / CrossRef 并单独抓目录，既浪费请求次数，也更容易触发限流。现在改为由 `top5_tracker.py` 在每次运行时统一抓取一次五大刊近期新文章和最新一期目录，再由 `run_all_trackers.py` 分发给主程序和各预设，分别对照自己的 `seen_*.json` 判断“本周是否新增”和“目录文章是否此前已推送”。

这次调整没有取消各脚本独立运行的能力。`journal_tracker.py`、`xu.py`、`huang.py`、`tan.py`、`yin.py` 仍可单独执行；只是每周 GitHub Actions 的正式入口改成统一调度脚本，以便把五大刊公共内容的抓取压缩为一次，同时保留各脚本自己的缓存、失败计数和收件人逻辑。

### 新增 Semantic Scholar 作为摘要补充备选源

JPE 和 Econometrica 的 RSS 摘要字段仅含卷期元数据，OpenAlex 对近期发表文章的覆盖存在延迟（部分文章需数周后才被收录）。本次在 OpenAlex DOI 查询失败后，新增 Semantic Scholar API 作为第二备选源（`https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}?fields=abstract`），无需 API Key，调用间隔 0.5 秒。运行日志新增各来源摘要命中数统计（RSS/CrossRef 自带 / OpenAlex / Semantic Scholar / 无摘要）。以上改动同步应用于全部五个脚本。

## 2026-04-20

### 新增 yin 预设脚本

新增 `yin.py`，用于追踪以下来源：

- 经济学 Top5：AER、RESTUD、JPE、Econometrica、QJE
- `Journal of Urban Economics`
- NBER 新发 Working Paper 中与区域经济相关的条目（按标题/摘要关键词筛选）

并在 `weekly_digest.yml` 中新增 `run_yin` 开关和 `EMAIL_RECIPIENT_YIN` 环境变量入口，支持每周自动运行与手动单独触发。

后续维护补充了 `yin.py` 的两项来源特定解析：

- NBER RSS 将作者拼在标题中（`Title -- by Authors`），脚本会拆分为独立标题和作者字段。
- NBER RSS 不提供日期字段，脚本会进入论文页面读取 `citation_publication_date` 作为发布日期。
- Journal of Urban Economics 只提供 `May 2026` 这类月份粒度日期，邮件中保留原始展示文本，同时内部使用 `date_key` 判断 21 天抓取窗口。

### 重做邮件正文版式

参考 AEA 期刊邮件风格，将正文从带色块的卡片布局改为白底目录式排版：去掉深蓝顶部横幅和浅蓝期刊块，期刊分区改用全大写标题配粗分隔线，文章条目去掉数字序号和条目间分割线，蓝色只保留给 Full article 链接，摘要以普通正文段落展示。抬头区保持简洁，只显示期次统计和阅读说明，下方不加分割线。

同时修正了 RSS 标题中 HTML 标签裸露的问题（`<em>`、`<i>` 等标签在转义前先行剥离），并对字号、行距和内边距做了整体微调，改善电脑端阅读体验。

### 移动缓存文件到 state 目录

仓库根目录原先同时放置脚本、文档、缓存和失败计数文件。随着四个追踪脚本稳定运行，`seen_*.json` 和 `fail_counts_*.json` 一共占据 8 个顶层文件，GitHub 首页显得杂乱，也不利于区分“人工维护文件”和“自动运行状态”。

本次新增 `state/` 目录，并将所有缓存和失败计数 JSON 移入其中。四个脚本的 `SEEN_FILE` 和 `FAIL_COUNTS_FILE` 改为从脚本所在目录定位到 `state/`，GitHub Actions 的缓存提交步骤也改为 `git add state/*.json`。

这次没有移动四个 `.py` 脚本，避免同时改动运行入口和状态路径。根目录保留 README、CHANGELOG、CLAUDE、requirements 和四个脚本，结构已经比之前清爽，运行方式仍然不变。

### 扩充维护记录

此前 README 只说明当前用法，较难看出项目为什么会有 CrossRef、OpenAlex、RSS 元数据过滤等特殊逻辑。本次新增并扩充 `CHANGELOG.md`，README 只保留简短更新入口，完整背景集中放在这里，方便以后排查类似问题。

### 修正 PNAS RSS 元数据误判为摘要

在 `huang.py` 的邮件中，PNAS 文章的摘要框里出现了卷号、期号、月份和 Significance 等信息，例如 `Proceedings of the National Academy of Sciences, Volume ..., Issue ...`。根因是 PNAS RSS 把这些内容放在 `summary` 字段里，脚本又直接把 `summary` 当作摘要。

本次调整在 `_is_real_abstract()` 中新增 PNAS 卷期元数据识别规则。命中这类模式时，脚本不再把它当作真实摘要展示，而是清空后尝试通过 OpenAlex DOI 精确查询补摘要。如果 OpenAlex 没有返回摘要，文章会进入无摘要组，避免把元数据显示在灰色摘要框里。

后续维护已在 `huang.py` 的 RSS 解析中补充 PNAS 作者字段清洗：当作者字符串中混入 `Author affiliations`、`Affiliations`、`Contributed by` 等机构元数据时，脚本会截断并仅保留作者部分，避免邮件里出现作者与机构粘连。

### 新增四个脚本的按期刊抓取水位文件

为 `journal_tracker.py`、`xu.py`、`huang.py`、`tan.py` 新增 `state/last_seen_by_journal_*.json` 写入逻辑。每次正式运行后，按每个期刊记录：

- `source`：`rss` 或 `crossref`
- `last_run_utc`：脚本本次运行时间（UTC）
- `new_count`：该期刊本次新增文章数量
- `last_article_date`：该期刊已抓取到的最新文章日期（YYYY-MM-DD）
- `last_updated_run_utc`：该期刊最近一次抓到新文章的运行时间

这样可以直接查看每个期刊“最新覆盖到哪一天”，并区分“本周无更新”和“长期无更新”。

## 2026-04-13

### 抓取窗口从 7 天扩展为 21 天

早期脚本只抓取最近 7 天文章。实际运行后发现，部分出版社的 RSS 发布时间和文章正式发表时间存在滞后，尤其是期刊 feed 更新不稳定时，7 天窗口容易漏掉刚进入 feed 但发布日期较早的文章。

本次将四个脚本的时间窗口统一扩展到 21 天。脚本仍然通过 `seen_*.json` 去重，所以窗口变长不会重复推送已发送文章；它主要提高容错能力，覆盖出版商 RSS 时间戳滞后和短期运行失败后的补偿空间。

### 将静态或失效 RSS 迁到 CrossRef

部分期刊不适合继续依赖 RSS：

- OUP 期刊（QJE、RES、RFS）的 RSS 是静态当期 feed。季刊或双月刊的间隔期内，feed 中文章日期可能长期停留在上一期出版日，导致时间窗口无法准确判断“新文章”。
- AJS 的 Chicago etoc feed 也存在静态当期问题，advance access 文章不会稳定出现在 RSS 中。
- SMR 的 Sage RSS 曾出现静默失效：请求不报错，但长期只返回旧内容，失败计数无法捕捉这种情况。

本次将这些期刊迁到 CrossRef，通过 ISSN 查询近 21 天发表的文章。这样牺牲了一些 RSS 的实时性，但换来更稳定的日期和 DOI 信息。

### 修复 Wiley 链接去重问题

Wiley feed 中同一篇文章可能带有 `?af=R` 这类链接参数。若缓存中存的是不带参数的链接，而新抓取结果带参数，脚本可能把同一篇文章识别为新文章。

本次统一去掉文章链接中的 `?af=R`，降低同一文章因 URL 形式不同而重复推送的概率。

### 一次性补跑与清理

由于抓取窗口和数据源都有调整，项目新增了一次性 `catchup.py` 和临时 GitHub Actions workflow，用于补齐迁移后可能遗漏的缓存记录。补跑完成后，临时脚本和 workflow 已删除，只保留常规每周运行流程。

## 2026-04-07

### 摘要补充从 CrossRef 改为 OpenAlex

最初尝试用 CrossRef 补充摘要，但实际覆盖不稳定。随后改为 OpenAlex API，通过 DOI 查询 `abstract_inverted_index` 并重建摘要文本。四个脚本都同步改造，保证主程序和附加预设行为一致。

这次改动也修复了 DOI 提取问题：脚本会从 RSS 的 DOI 字段、文章链接或缓存 ID 中提取 `10.xxxx/...` 格式 DOI，再用 DOI 精确查询 OpenAlex。

### 移除标题搜索兜底

早期摘要补充逻辑包含标题搜索兜底：如果没有 DOI，就用标题去外部 API 搜索摘要。实际测试中，这种方式可能把经济学文章匹配到无关领域的同名或近似标题文章，造成摘要张冠李戴。

本次移除标题搜索，只保留 DOI 精确查询。结果是摘要覆盖率可能略低，但错误摘要的风险大幅下降。对自动邮件摘要来说，宁可显示无摘要，也不应显示错摘要。

### 过滤 RSS 元数据占位摘要

一些 RSS 源的 `summary` 字段不是摘要，而是卷期、页码、EarlyView、Ahead of Print 或出版日期等元数据。此前脚本会把这些文本放进摘要框，影响阅读。

本次新增 `_is_real_abstract()`，先判断 `summary` 是否像真实摘要。若文本为空、过短，或明显是 `Publication date:`、`EarlyView`、`Ahead of Print` 等占位内容，就不当作摘要展示，并进入 OpenAlex 补摘要流程。

### ScienceDirect 特殊处理

ScienceDirect RSS 对若干 Elsevier 期刊只提供 PII 链接，不提供公开 DOI。它的 `summary` 字段也常常是元数据，不是真摘要。脚本因此跳过 ScienceDirect 文章的 OpenAlex 摘要补充，避免用错误 DOI 或标题搜索造成错配。

同时，ScienceDirect 的作者和发布日期常藏在 summary 元数据中。本次新增正则解析，从 `Author(s):` 和 `Publication date:` 中提取作者和日期。这样即使没有摘要，邮件仍能显示更完整的基础信息。

### 邮件布局重构

邮件原先把所有文章按期刊列出，摘要质量参差不齐时阅读体验不稳定。本次改为每个期刊内部分两组：

- 有真实摘要的文章排前，摘要放入灰色框。
- 无摘要文章排后，并在组前显示提示，说明需要点击标题查看全文。

这次也去掉了摘要框中的 `Abstract ▸` 标签，调整期刊标题栏样式，让每个期刊分区更醒目。

## 2026-04-06

### 定时运行方式短暂调整后恢复

曾短暂移除 GitHub Actions 的 schedule 触发，尝试使用外部 cron 控制定时运行。随后恢复仓库内置 schedule，让项目继续保持“Fork 后只靠 GitHub Actions 自动运行”的使用方式。

## 2026-03-30

### 新增附加预设

项目最初只有主程序。随后新增三个独立附加预设：

- `xu.py`：聚焦经济学核心期刊。
- `huang.py`：覆盖经济、社会、政治、金融和经济史方向。
- `tan.py`：面向经济、公共和卫生经济学方向。

这些脚本保持独立维护，不共享代码。每个脚本有自己的收件人环境变量、缓存文件和失败计数文件，方便不同收件人定制期刊范围，也避免一个脚本的状态影响另一个脚本。

### 支持手动选择运行脚本

GitHub Actions 的 `workflow_dispatch` 增加了布尔开关。手动触发时，可以只运行主程序或某个附加预设，适合测试单个收件人、补发某个版本，或排查某个脚本的问题。定时触发时，四个脚本仍按常规一起运行。

### 修正 tan 预设范围

`tan.py` 曾包含一些金融、政治学和经济史期刊。后来根据定位调整为经济、公共和卫生经济学方向：删除不匹配的期刊，新增 Journal of Health Economics、Health Economics、Social Science & Medicine 等期刊，并同步修正文档中的领域说明。

### 调整主程序期刊范围

主程序 `journal_tracker.py` 从 19 个期刊调整为 16 个期刊。Labour Economics、American Journal of Political Science、PNAS 等不再放在主程序中，主程序更集中于经济学、金融和经济史核心期刊；更宽的跨学科覆盖留给 `huang.py`。

### 显示完整摘要

早期邮件会截断摘要，只显示前 300 个字符。后来四个脚本都移除截断限制，RSS 或 CrossRef/OpenAlex 能提供完整摘要时，邮件直接展示完整文本，减少读者反复点击原文页面的次数。

### 邮件标题加入期号

四个脚本新增 `START_DATE = date(2026, 3, 30)`，用发送日期计算第几期。正式邮件标题采用 `第N期 · Journal Weekly Digest · ...` 格式，测试邮件标题加 `测试` 前缀，便于在邮箱中区分正式推送和测试推送。

### 本地缓存文件处理

远端 GitHub Actions 每次运行后会更新 `seen_*.json` 和 `fail_counts_*.json` 并提交回仓库。本地开发时，这些文件可能长期落后于远端，容易造成 `git status` 噪音或误判缓存状态。

本次对缓存文件执行 `git update-index --skip-worktree`。本地不再追踪这些文件的日常变化；需要核查真实缓存时，应查看 `origin/main` 中的文件，而不是依赖本地副本。

### RSS 失败告警

四个脚本加入 `fail_counts_*.json`。某个期刊抓取成功时计数归零，抓取失败时计数加 1。连续失败达到 5 次时，脚本会向 `EMAIL_ALERT` 发送告警邮件，列出期刊名、失败次数和错误信息。

这个机制主要覆盖 RSS URL 失效、网络错误、API 错误等显性失败。对于“请求成功但内容长期不更新”的静默失效，仍需结合人工检查或迁移到 CrossRef。

### 主题筛选高亮草案

README 和本地记录中加入了主题筛选高亮的设计草案。设想是在每个脚本中配置关键词组，先把命中特定主题的文章放到邮件顶部，再显示普通期刊分区。该功能还未实现，只作为后续方向保留。

## 2026-03-29

### 项目初始化

项目初始化时建立 `journal_tracker.py`，通过 GitHub Actions 每周一北京时间 09:00 自动运行。脚本从 RSS 和 CrossRef 抓取新文章，生成 HTML 邮件，并通过 163 SMTP 发送。

初始版本已经包含去重缓存：每次发送后把文章 ID 写入 `seen_articles.json`，下次运行只推送缓存中没有出现过的新文章。这是后续多脚本、多收件人和补跑机制的基础。
