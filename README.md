# 网络爬虫设计与实现

一个用 Python + tkinter 实现的图形化论文信息爬虫。程序从 arXiv 列表页、ACL Anthology 论文页等种子地址出发，按队列策略抓取网页，提取论文的标题、作者、摘要、关键词、发表时间、URL 和 PDF 链接，并保存到 SQLite、CSV 和本地 PDF 目录。

## 功能概览

- 三种队列策略：广度优先（BFS）、深度优先（DFS）、大站优先（Priority）。
- 支持多个种子 URL，可在 GUI 中逐行填写，也可以在命令行重复使用 `--seed`。
- 遵守 robots.txt：按站点缓存规则，读取 `Crawl-delay` 并在请求之间等待。
- URL 归一化与去重：去除 fragment、末尾斜杠，处理 arXiv 版本号和 `?context=...` 参数。
- 论文元数据解析：`citation_title`、`citation_author`、`citation_abstract`、`citation_pdf_url` 等标签，并兼容 arXiv、ACL Anthology 的页面结构。
- 抓取异常处理：网络错误和 429/5xx 状态码重试，404/403 不重试；解析失败、PDF 下载失败只跳过当前页面，不终止整个任务。
- 图形界面：开始/停止、策略选择、最多页数、多行种子、PDF 开关、结果表、运行日志和状态栏。
- 结果保存：SQLite 数据库、CSV 文件、PDF 文件。
- 可选 PDF 下载：校验 `Content-Type`、文件头 `%PDF-`，限制 50 MB，使用 `.part` 临时文件原子写入。

## 题面要求对照

| 题目要求 | 本项目实现 |
| --- | --- |
| 请求队列的 BFS / DFS / 大站优先策略，至少实现一种 | `frontier.py` 实现三种策略，`step3_crawl.py` 统一调度 |
| Robots 协议解析与遵守 | `robots_policy.py` 按站点读取 robots.txt，检查 `can_fetch` 和 `crawl_delay` |
| URL 去重 | `normalize_url` + `seen` 集合；种子和链接入队前都会归一化 |
| PDF 链接 | 解析 `citation_pdf_url`，记录到数据库/CSV，可选下载 |
| 提取标题、作者、摘要、关键词、发表时间、URL | `step2_parse.py` 的 `parse_paper` |
| 保存结果 | `storage.py` 写 SQLite 和 CSV；`pdf_downloader.py` 保存 PDF |
| 爬取速率控制 | `RobotsPolicy` 读取站点 `Crawl-delay`；默认间隔 15 秒；单线程串行请求 |
| 监控状态、记录日志、异常处理 | `logging` 写控制台和 `logs/crawl.log`；`fetcher.py` 重试；抓取/解析/PDF 失败隔离 |
| 友好 GUI、开始/停止、显示状态和结果 | `gui.py`：tkinter 界面、后台线程、结果表、日志、状态栏 |

## 环境要求

- Python 3.10 及以上，推荐 Python 3.12。
- Windows 自带 tkinter；Linux 如没有 tkinter，可先安装 `python3-tk`。
- 第三方依赖见 `requirements.txt`：
  - `requests`：发送 HTTP 请求
  - `beautifulsoup4`：解析 HTML
  - `lxml`：BeautifulSoup 的 HTML 解析器

安装依赖：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

如果已经在使用全局 Python，并且依赖已安装，可以直接运行，不必创建虚拟环境。

## 快速开始

### 图形界面

```powershell
python gui.py
```

界面操作：

1. 在“种子 URL”中填写一个或多个地址，每行一个，也可以用逗号或空格分隔。
2. 设置“最多页数”。注意这个数字包含种子页和后续抓取页。
3. 选择策略：`BFS（广度优先）`、`DFS（深度优先）`、`大站优先（Priority）`。
4. 需要下载 PDF 时勾选“下载 PDF”。
5. 点击“开始爬取”；运行中可点击“停止”。
6. 结果表显示标题、作者、发表时间、PDF 状态和 URL；下方显示运行日志和状态。

默认种子是 `https://arxiv.org/list/cs.CL/2017-06`，也可以在界面中替换为自己的种子。

### 命令行

查看参数：

```powershell
python step3_crawl.py --help
```

默认 BFS，抓取 4 页：

```powershell
python step3_crawl.py --strategy bfs --max-pages 3
```

多站点大站优先并下载 PDF：

```powershell
python step3_crawl.py --strategy priority --max-pages 4 --seed "https://arxiv.org/list/cs.CL/2017-06" --seed "https://aclanthology.org/2023.acl-long.1/" --download-pdf
```

参数说明：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--strategy` | `bfs` | 队列策略，可选 `bfs`、`dfs`、`priority` |
| `--max-pages` | `4` | 最多尝试抓取的页面数，包含种子页 |
| `--seed` | arXiv 列表页 | 种子 URL，可重复使用，填写多个 |
| `--download-pdf` | 关闭 | 抓取到论文后尝试下载其 PDF |

命令行运行结束后会自动写入数据库、导出 CSV。日志同时输出到终端和 `logs/crawl.log`。

## 项目结构

```text
web_spider/
├─ gui.py               # tkinter 图形界面
├─ step3_crawl.py       # 爬虫调度、CLI、统计
├─ frontier.py          # BFS / DFS / 大站优先队列
├─ fetcher.py           # requests 请求、重试
├─ robots_policy.py     # robots.txt 解析与缓存
├─ step2_parse.py       # 论文元数据解析
├─ storage.py           # SQLite 与 CSV 保存
├─ pdf_downloader.py    # PDF 流式下载与校验
├─ step1_fetch.py       # 单页抓取示例
├─ requirements.txt
├─ README.md
├─ data/                # 运行后生成：papers.db、papers.csv、pdfs/
└─ logs/                # 运行后生成：crawl.log
```

`data/` 和 `logs/` 是运行产物，默认被 `.gitignore` 忽略，不会提交到 Git 仓库。

## 架构与数据流

整体分为四层：

1. **界面层**：`gui.py` 负责收集参数、显示状态、结果和日志。
2. **调度层**：`step3_crawl.py` 负责种子归一化、队列调度、robots 检查、限速、解析和统计。
3. **采集/解析层**：`fetcher.py` 下载 HTML，`step2_parse.py` 解析论文字段，`pdf_downloader.py` 下载 PDF。
4. **存储层**：`storage.py` 把结果写入 SQLite 和 CSV。

一次抓取的大致流程：

```text
种子 URL
  → normalize_seeds / allowed_hosts
  → frontier.push(seed, depth=0, is_seed=True)
  → frontier.pop() 取出 URL
  → robots.can_fetch() 检查是否允许
  → 等待 Crawl-delay（或 stop_event 可中断的等待）
  → fetch_html() 请求 HTML（失败时重试）
  → is_paper_url() 判断是否为论文详情页
  → parse_paper() 提取字段
  → 可选：download_pdf() 下载 PDF
  → on_paper() 通知 GUI / 收集结果
  → extract_links() 提取链接
  → URL 归一化、站点过滤、seen 去重
  → 新链接加入 frontier，深度 +1
```

### GUI 为什么要用后台线程

tkinter 的控件只能在主线程操作。如果直接在“开始爬取”按钮的回调里运行 `crawl()`，界面会卡住，按钮无法响应，日志也不会刷新。

当前 GUI 的做法：

- 主线程：创建 tkinter 窗口，处理按钮事件。
- 后台线程：运行 `crawl()`，不直接操作任何控件。
- 线程通信：用 `queue.Queue` 传递日志、论文结果、完成和错误消息。
- 主线程定时用 `root.after(100, ...)` 从队列取消息，再更新 Treeview、日志框和状态栏。

日志通过自定义的 `QueueHandler` 插入同一个消息队列。后台线程结束或出错时，也会向队列写入 `done` / `error` 消息。

## 大站优先策略的实现

这里的“大站优先”是**站点级**的优先：根据一个站点已经发现了多少 URL 来近似它的规模，规模越大，越优先抓取。它不是论文权威度或影响因子排序。

### 1. 统计每个站点已经发现的 URL 数

`step3_crawl.py` 中维护一个 `domain_seen` 计数器：

- 每个种子 URL 先计 1。
- 每发现一个新链接（已经过归一化、站点过滤，且没有出现在 `seen` 中），对应域名计 1。

实现代码在 `step3_crawl.py` 的 `crawl()` 中：

```python
domain_seen = Counter()
for seed in seeds:
    domain_seen[domain_of(seed)] += 1

site_score_fn = lambda url: dynamic_site_score(url, domain_seen)
frontier = make_frontier(strategy, site_score_fn=site_score_fn)

for link in extract_links(html, url, allowed_hosts):
    if link not in seen:
        seen.add(link)
        domain_seen[domain_of(link)] += 1
        frontier.push(link, depth + 1)
```

### 2. 把 URL 数量映射为 0~100 的站点分

`frontier.py` 的 `dynamic_site_score()`：

```python
site_score = min(100, round(20 * math.log10(1 + count)))
```

`count` 是该域名已发现的 URL 数。分数例如：

| 已发现 URL 数 | 站点分 |
| ---: | ---: |
| 1 | 6 |
| 10 | 21 |
| 51 | 34 |
| 100 | 40 |
| 1000 | 60 |
| 100000 | 100 |

使用对数是因为 URL 数量增长很快，取对数可以避免“大站”分数无限拉大；上限 100 保证不同维度的权重稳定。

### 3. 页面类型和深度作为次要排序因素

`frontier.py` 的 `page_type_bonus()`：

| URL 特征 | 加分 |
| --- | ---: |
| 路径包含 `/list/` | 30 |
| 路径包含 `/abs/` | 20 |
| 路径包含 `/pdf/` 或以 `.pdf` 结尾 | 10 |
| 其他 | 0 |

最终优先级：

```text
priority = 站点分 * 1000 + 页面类型加分 * 10 - 深度 * 5
```

站点分主导排序；同一站点内，列表页 > 摘要页 > PDF 页，浅层页面 > 深层页面。

### 4. 用优先队列取 URL

`PriorityFrontier` 使用 `heapq`：

```python
score = priority_score(url, depth, self._site_score_fn)
if is_seed:
    score += SEED_BOOST          # 1_000_000_000
heapq.heappush(self._heap, (-score, next(self._seq), url, depth))
```

- `heapq` 是小根堆，所以入堆时放 `-score`，分数大的先出。
- `seq` 是递增序列号，分数相同时按入队先后出队（FIFO），同时避免元组比较落到 URL 字符串上。
- 种子页统一加上 `SEED_BOOST`，保证用户填写的每个种子都先被优先处理；仍然要经过 robots 检查，robots 不允许时会被跳过。

### 5. 一个例子

假设同时填写两个种子：

```text
https://arxiv.org/list/cs.CL/2017-06
https://aclanthology.org/2023.acl-long.1/
```

刚开始两个站点的 `domain_seen` 都是 1，站点分都是 6；两个种子因为有 `SEED_BOOST`，都会先于普通链接出队。种子抓取后，如果 arXiv 列表页新发现 51 个论文链接，arXiv 的计数变为 52，站点分升到 34；之后入队的 arXiv 论文页会以更高的站点分进入优先队列，在同样条件下先于 ACL 的新链接被处理。

### 6. 当前实现的限制

- “大站”是用**已发现 URL 数**近似，不是真实的站点流量、页面总数或外部排名。
- 分数是在链接**入队时**计算的；之后某个站点计数增加，已经进入堆里的旧条目不会自动重算分数。
- 优先队列是严格优先，没有做老化（aging）、配额或公平调度，小站可能长期排不过大站。
- 只抓一个站点时，所有链接站点分相同，策略会退化成“页面类型 + 深度 + FIFO”排序，效果接近 BFS。
- 当前没有接入论文权威度、影响因子或被引用次数；这些需要额外的数据源，本项目没有使用 CSV 快照或在线 API。

## robots.txt 与请求速率

`robots_policy.py` 使用标准库 `urllib.robotparser.RobotFileParser`：

- 以 `CourseSpider` 作为 User-Agent。
- 每个 host 只读取一次 `robots.txt`，并缓存解析器。
- `can_fetch(url)` 判断当前 URL 是否允许抓取。
- `crawl_delay(url)` 读取 `Crawl-delay`；没有声明时使用默认值 15 秒。

`step3_crawl.py` 在每次请求前检查 robots，禁止时跳过并计入 `skipped`；请求之间按 `crawl_delay` 等待。种子页的 robots 延迟会在日志中打印，例如：

```text
robots delay arxiv.org: 15.0
```

因为只有一个工作线程，所有请求都是串行发出的，不会并发压垮站点。

## 异常处理与重试

- `fetcher.py` 对 `requests.HTTPError` 和 `requests.RequestException` 分别处理。
- 可重试状态码：429、500、502、503、504；默认最多 3 次。
- 404、403 等不可重试状态码直接抛出，不浪费请求。
- 网络超时、连接失败会重试；重试间隔使用当前站点的 robots 延迟。
- `step3_crawl.py` 捕获单页的抓取失败、解析失败和 PDF 失败，记录日志并继续后续页面。
- 解析论文时，如果页面没有 `citation_title`，`parse_paper()` 会抛出 `ValueError`，当前页面被计为解析失败。
- 停止通过 `threading.Event` 实现；在开始下一页、等待 robots 延迟、等待 PDF 延迟时会检查停止事件。已经开始的单次 HTTP 请求或 PDF 传输不会被强行中断。

## 结果保存

### SQLite

`storage.py` 默认写入 `data/papers.db`，表 `papers` 的字段：

```text
id, url, title, authors, abstract, keywords,
publish_date, pdf_url, pdf_path, fetched_at
```

- `url` 有 UNIQUE 约束；重复论文使用 `INSERT OR IGNORE` 跳过。
- 重复论文如果这次拿到了新的 `pdf_path`，会更新原来的 `pdf_path`。
- `authors` 和 `keywords` 以 JSON 字符串保存。
- `fetched_at` 记录 UTC 时间。

### CSV

`storage.py` 默认导出 `data/papers.csv`：

- 编码为 `utf-8-sig`，方便 Excel 打开。
- 字段：`title, authors, abstract, keywords, publish_date, url, pdf_url, pdf_path`。
- `authors` 和 `keywords` 用 `; ` 连接。

### PDF

`pdf_downloader.py`：

- 默认保存到 `data/pdfs/`。
- 文件名由 URL 最后一段生成，做字符清理；名称为空时用 URL 的 SHA-1 前 16 位。
- `Content-Type` 必须是 `application/pdf` 或 `application/octet-stream`。
- 先写入 `*.part`，检查前 5 个字节是 `%PDF-`，再原子替换为正式文件。
- 单个文件最大 50 MB；失败时清理 `.part` 文件。
- 下载前同样会检查 robots，并等待 robots 延迟。

## 测试与验收

当前仓库没有单独提交 pytest 测试目录，开发时使用临时脚本和真实站点进行验收。验收内容包括：

- URL 归一化与去重：`#content`、`v1`、`?context=cs`、末尾斜杠。
- 三种策略的出队顺序；多种子时动态站点分的变化。
- arXiv/ACL 元数据解析；缺少标题时的异常。
- SQLite 新增、重复跳过、`pdf_path` 更新；CSV 导出。
- robots 规则：`crawl_delay=15`、abs 允许、search 拒绝。
- 404 不重试；429/5xx、网络错误重试。
- PDF 文件名、`%PDF-` 校验、PDF 成功/失败计数。
- GUI 开始/停止、结果表、日志、完成后控件状态恢复。

下面命令可用于快速冒烟检查：

```powershell
python -c "import step3_crawl, gui, storage, pdf_downloader, robots_policy"
python step3_crawl.py --strategy bfs --max-pages 3
python step3_crawl.py --strategy priority --max-pages 4 --seed "https://arxiv.org/list/cs.CL/2017-06" --seed "https://aclanthology.org/2023.acl-long.1/"
```

## 已知限制

- 目前重点适配 arXiv 和 ACL Anthology；其他站点使用通用的 `citation_*` meta 标签解析和“路径带数字”的启发式判断，不能保证每个网站都能正确识别论文页。
- “大站优先”使用的是站点已发现 URL 数，不是站点真实规模或权威度；单站点时区分度有限。
- 严格优先队列没有防饿死机制；如果需要公平性，可以考虑增加配额、老化或按域名轮转。
- GUI 只有一个后台工作线程，抓取是串行的；这有利于遵守请求间隔，但不适合大规模并发采集。
- 停止不会中断已经发出的单个 HTTP 请求或正在传输的 PDF；需要等当前操作结束。
- 测试过程中留下过历史数据库记录；这些数据位于被忽略的 `data/` 目录，不会进入 Git 仓库。
