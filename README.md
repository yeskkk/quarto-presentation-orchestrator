# Quarto Presentation Orchestrator

这是一个面向 **Codex CLI + Quarto** 的 presentation 制作项目骨架。它把任务规划、用户确认、内容制作、独立审核、HTML/PDF 发布、共享参考文献、UTC 日志与三分钟监督检查组织成一个可审计的状态机。

默认分工如下：

- 主代理：规划者与监督者，不深入制作具体课件；
- `worker1`：内容作者与 Quarto 执行者，解决渲染问题并检查实际输出后提交审核；
- `worker2`：平时不启动，只有收到有效审核申请才启动；它先独立审核，不合格就打回，合格后封存 approved source，最后只做机械性的正式构建与发布。

两个 custom agent 默认使用：

```toml
model = "gpt-5.6-sol"
model_reasoning_effort = "max"
```

若当前 Codex 客户端或账户不接受 `max`，应在 `.codex/config.toml` 和两个 custom-agent TOML 中统一改成 `xhigh` 或 `high`，不能只改其中一个文件。

## 1. 输出架构

项目现在只保留一条默认渲染链：

```text
canonical presentation.qmd
          │
          │ Quarto 只执行一次代码并渲染一次
          ▼
self-contained Reveal.js HTML ────────► 正式授课文件
          │
          │ Playwright / headless Chromium
          │ 装入同一 HTML 的 ?print-pdf 打印视图
          ▼
PDF fallback ─────────────────────────► 备用课件
```

这意味着：

- 不再使用 Beamer、XeLaTeX、LuaLaTeX 或 TeX Live；
- 不经过 Marp，也不维护第二种 Markdown 方言；
- Python/Jupyter 代码只在生成 HTML 时执行一次；
- PDF 是已生成 HTML 的浏览器打印视图，而不是另一套排版系统重新解释 `.qmd`；
- 渲染报告会记录 HTML 的 SHA-256 作为 PDF 的输入哈希；审核和发布时会再次核对该关系。

模板默认使用：

```yaml
format:
  revealjs:
    embed-resources: true
    self-contained-math: true
    width: 1600
    height: 900
    pdf-separate-fragments: false
    pdf-max-pages-per-slide: 1
```

因此逐步出现的 fragments 在备用 PDF 中默认合并为静态最终状态，而不是为每一步复制一页。演讲者备注、视频和交互不会自然变成完整的静态内容，所以不可缺少的定义、论证和结论必须出现在幻灯片正文中。

少量屏幕/打印差异可以在同一源文件中使用本项目主题定义的：

```markdown
::: {.screen-only}
只在课堂 HTML 中显示的非关键操作提示。
:::

::: {.print-only}
只在 PDF 打印视图中显示的静态替代提示。
:::
```

这两个 class 只能用于轻量适配，不得形成两套不同的讲稿。

## 2. 首次问询与 TASK.md

若没有活动任务，主代理应一次性询问：

1. 课程或报告题目，唯一必填；
2. 目标听众；
3. 总体大纲；
4. 演讲策略；
5. 参考文献；
6. 每份 presentation 发布后暂停，还是全部发布后才暂停。

若是课程，还会询问课次和每次名义时长。时长只用于估计材料总量，presentation 单元仍按内容逻辑划分。

主代理随后建立：

```text
tasks/<task-slug>/TASK.md
```

它必须把具体路径告诉用户并等待明确确认。确认绑定到文件哈希：

```bash
qpres task present <slug>
# 用户明确确认当前版本
qpres task confirm <slug>
qpres task gate <slug>
```

`present` 保存展示版本和 SHA-256；`confirm` 只接受完全相同的版本。TASK.md 改动一个字符，旧确认就失效。确认正文另存为：

```text
tasks/<task-slug>/state/TASK.confirmed.md
```

worker 目录建立后总体计划被冻结。误改可运行：

```bash
qpres task restore-confirmed <slug>
```

实质改变总体计划时，应暂停旧任务并建立重新确认的新任务版本。

## 3. 审核链与目录分离

worker1 的审核申请冻结：

- 当时的 Quarto 源文件；
- 实际生成的 Reveal.js HTML；
- 从该 HTML 打印出的 PDF；
- 渲染报告；
- worker1 自查记录；
- 源文件、HTML、PDF、报告与 TASK.md 的相关哈希。

worker2 审核冻结快照，不审核仍在变化的 draft。批准后，该快照被复制到 worker2 的 approved source。最终发布还会核对：

```text
PDF input HTML hash == approved/released HTML hash
```

目录结构如下：

```text
tasks/<slug>/
├── TASK.md
├── downloads/
│   ├── originals/
│   ├── text/
│   ├── metadata/
│   └── INDEX.md
├── logs/planner.jsonl
├── state/task.json
├── workers/
│   ├── worker1/
│   │   ├── assignments/<id>/TASK-worker-1.md
│   │   ├── drafts/<id>/source/
│   │   ├── drafts/<id>/build/
│   │   ├── requests/<id>/request-0001/
│   │   └── logs/activity.jsonl
│   └── worker2/
│       ├── assignments/<id>/TASK-worker-2.md
│       ├── reviews/<id>/
│       ├── approved/<id>/source/
│       ├── approved/<id>/build/
│       └── logs/activity.jsonl
└── deliverables/<id>/
    ├── <id>.html
    ├── <id>.pdf
    ├── source/
    ├── REVIEW.md
    ├── render-report.json
    └── release.json
```

worker2 不会作为空闲 agent 常驻。主代理只在 `qpres review request` 已产生有效请求后才启动它。

## 4. 环境要求

必须具备：

- Python 3.11 或更新版本；
- Codex CLI，并已登录；
- Quarto CLI；
- Playwright Python 包和一个可用的 Chromium-family 浏览器；
- `pdftotext`。

Tesseract 仅在扫描版或文本极少的 PDF 需要 OCR 时必需。

首次运行 `scripts/bootstrap.py` 会：

1. 建立 `.venv`；
2. 安装项目和 Python 依赖；
3. 默认尝试把与 Playwright 匹配的 Chromium 安装到项目自己的：

   ```text
   .playwright-browsers/
   ```

4. 运行 `qpres doctor`。

若本机已有 Chromium、Chrome 或 Edge，浏览器后端也会尝试使用它们。可显式指定：

```bash
export QPRES_BROWSER_EXECUTABLE=/path/to/chromium
```

或指定 Playwright channel：

```bash
export QPRES_BROWSER_CHANNEL=chrome
```

Windows PowerShell：

```powershell
$env:QPRES_BROWSER_EXECUTABLE = "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

浏览器诊断和安装命令：

```bash
qpres browser status
qpres browser install
```

在受支持的 Linux 环境中，确需安装系统库时可以运行：

```bash
qpres browser install --with-deps
```

该命令可能调用系统包管理器并要求管理员权限，不应在未检查环境时随意执行。

不再需要 LaTeX 环境。中文显示依赖浏览器可访问的本机字体或已合法放入 source tree 的字体资源；worker1 仍须检查 HTML 和 PDF 是否缺字、替换字体或发生换行灾难。

Quarto source tree 不得包含符号链接。需要的素材必须真实复制进去，以免构建依赖审核范围之外的路径。

## 5. 启动

### Windows PowerShell

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\start.ps1
```

也可以运行：

```bat
start.cmd
```

### Linux / macOS

```bash
chmod +x start.sh
./start.sh
```

默认启动器按用户选定的模式执行：

```text
codex --strict-config --dangerously-bypass-approvals-and-sandbox --search ...
```

Codex 首次进入目录时若要求信任项目，必须先检查源码与外部隔离条件，再选择是否信任；未信任时项目级 `.codex/` 配置可能不会加载。

更安全的替代启动器：

```bash
./start-safe.sh
```

```powershell
.\start-safe.ps1
```

安全版使用 workspace-write sandbox 与按需批准。

## 6. 极重要的安全边界

无审批/无沙箱模式意味着 Codex 和 subagents 技术上可以访问当前操作系统账户能访问的一切。目录约定、哈希、状态机与 `qpres audit` 只能审计常见越界，不能形成操作系统级隔离。

默认危险启动器只应放在：

- 一次性 VM 或容器；
- 专用低权限账户；
- 只挂载项目和必要参考资料的文件系统；
- 不包含 SSH 私钥、浏览器登录态、云凭证和无关私人文件的环境。

详见 `docs/SECURITY.md`。

## 7. 渲染命令

通常由 worker 执行：

```bash
qpres render <slug> --presentation p01 --stage worker1 --format both
```

`--format both` 的实际动作是：

1. Quarto 以 `revealjs` 渲染一次；
2. 检查 HTML 是否是自包含、可离线使用的单文件；
3. 由 Playwright 把这份自包含 HTML 装入 `about:blank?print-pdf`，不依赖 localhost 或 `file:` 导航；
4. 启动 headless Chromium，并等待 Reveal.js、字体、图片、MathJax、Plotly 和 Mermaid 尽可能完成；
5. 打印 PDF；
6. 检查 PDF 结构、页数和基本页面方向；
7. 记录浏览器实际读取的 HTML SHA-256，并与渲染产物哈希核对。

`--format pdf` 仍必须先生成 HTML，因为 PDF 没有独立后端。该模式会保留这份中间 HTML，以便审计来源。`--format html` 只生成 HTML，不能用于提交完整审核申请。

机械检查不会代替人工检查。worker1 和 worker2 都必须实际查看 HTML 和 PDF，尤其检查：

- 页面溢出和截断；
- 数学公式、CJK 字体和特殊符号；
- 图形尺寸与分辨率；
- fragments 合并后的静态可读性；
- 交互图在打印视图中的表现；
- speaker notes 中是否藏有不可缺少的内容。

## 8. 三分钟监督

worker 活跃期间，主代理至多每 180 秒运行：

```bash
qpres supervise <slug> --record
```

也可以启动报警器：

```bash
.venv/bin/python scripts/run-supervision-watch.py <slug>
```

Windows：

```powershell
.venv\Scripts\python.exe scripts\run-supervision-watch.py <slug>
```

报警器只记录和提示，不代替主代理判断。主代理仍要决定继续、steer、停止或重启。

## 9. 参考文献处理

所有 worker 共享：

```text
tasks/<slug>/downloads/
```

使用：

```bash
qpres reference ingest <slug> <文件或URL>
```

PDF 处理顺序为：

1. 调用 `pdftotext -layout`；
2. 若失败或文本稀疏，用 `pypdf` 再提取；
3. 若仍稀疏且 OCR 模式为 `auto`，用 PyMuPDF 渲染页面，再调用 Tesseract；
4. 保存 UTF-8 文本、原件、SHA-256、来源与抽取报告。

文本抽取和 OCR 不能可靠恢复数学公式、图表或精确分页。涉及这些内容时必须返回原 PDF 核对。

## 10. 常用命令

```text
qpres doctor
qpres browser status
qpres browser install

qpres task init
qpres task present
qpres task confirm
qpres task gate
qpres task status
qpres task continue
qpres task restore-confirmed

qpres workers init
qpres worker assignment-check
qpres worker heartbeat
qpres log add

qpres reference ingest
qpres render

qpres review request
qpres review decide
qpres review revoke
qpres review finalize
qpres review status

qpres supervise
qpres audit
```

运行 `qpres <command> --help` 查看完整参数。

## 11. 本地检查

仅初始化环境：

```bash
python scripts/bootstrap.py
```

跳过 Chromium 下载：

```bash
python scripts/bootstrap.py --skip-browser-install
```

诊断：

```bash
.venv/bin/qpres doctor --strict
```

测试：

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check src tests scripts
```

## 12. 已知限制

1. Codex subagent 的 spawn、steer、stop、restart 仍由 Codex 会话执行；本项目不是独立的 Codex App Server 调度器。
2. 若 Codex 主进程本身崩溃，仓库内的三分钟报警器不能替它继续管理 agent。
3. 危险模式下的 worker 目录是可审计约定，不是安全沙箱。
4. Chromium PDF 能较好保留 HTML 视觉结构，但不会保留动画、视频、任意交互或演讲者视图。
5. `pdf-max-pages-per-slide: 1` 会避免一张幻灯片跨页，但内容过多时可能被截断；因此必须人工检查。
6. 后端已避免 localhost 与 `file:` 导航，但某些企业策略仍可能禁止 headless Chromium、浏览器 PDF 打印或本地字体访问；`qpres doctor` 会报告浏览器能否实际启动。
7. worker 初始化后 TASK.md 被冻结；尚未实现只使受影响单元失效的正式中途修订协议。

## 13. 配置位置

- 主代理规则：`AGENTS.md`
- 工作流说明：`docs/WORKFLOW.md`
- Codex 多代理配置：`.codex/config.toml`
- worker1：`.codex/agents/worker1.toml`
- worker2：`.codex/agents/worker2.toml`
- TASK 模板：`templates/TASK.template.md`
- worker 模板：`templates/TASK-worker-*.template.md`
- Quarto 模板：`templates/presentation.qmd`
- Reveal.js 主题与打印 class：`templates/theme.scss`
- CLI 源码：`src/qpres/`
- Chromium 后端：`src/qpres/browser_pdf.py`
- 验证记录：`docs/VALIDATION.md`
