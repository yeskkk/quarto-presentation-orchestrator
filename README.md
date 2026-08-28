# Quarto Presentation Orchestrator

这是一个面向 **Codex CLI + Quarto** 的 presentation 制作项目骨架。它把任务规划、用户确认、内容制作、独立审核、HTML/PDF 双格式渲染、共享参考文献、UTC 日志与三分钟监督检查组织成一个可审计的状态机。

默认工作方式符合以下分工：

- 主代理：规划者与监督者，不深入制作具体课件；
- `worker1`：内容作者与 Quarto 执行者，先解决所有渲染错误并自行检查实际输出，再提交审核；
- `worker2`：平时不启动，只有收到有效审核申请才启动；先独立审核内容，不合格就打回；合格后封存 approved source，最后只做机械性的正式渲染与发布。

默认两个 custom agent 均使用：

```toml
model = "gpt-5.6-sol"
model_reasoning_effort = "max"
```

`max` 需要当前客户端与账户支持。若 Codex 拒绝该推理强度，可在
`.codex/config.toml` 与两个 custom-agent TOML 中统一降为 `xhigh` 或
`high`；不要只改其中一处而造成角色配置漂移。

项目同时提供了用户指定的无审批/无沙箱启动器，以及一个更安全的替代启动器。

## 1. 项目能解决什么

启动后，Codex 会先检查环境与已有任务。若没有任务，它应当一次性询问：

1. 课程或报告题目（唯一必填项）；
2. 目标听众；
3. 总体大纲；
4. 演讲策略；
5. 参考文献；
6. 每份课件通过审核后暂停，或全部课件通过审核后才暂停。

若是课程，还会询问课次与每次名义时长。时长只用于判断材料总量，presentation 单元按内容逻辑划分。

主代理随后生成：

```text
tasks/<task-slug>/TASK.md
```

它必须把具体路径告诉用户，并等待用户确认。项目会记录当时的 SHA-256；只有用户明确确认同一版本后，主代理才能创建 worker 目录。TASK.md 一旦改动，旧确认立即失效。

## 2. 关键设计

### 2.1 哈希化用户确认门

```text
qpres task present <slug>
# 用户明确确认当前文件
qpres task confirm <slug>
qpres task gate <slug>
```

`present` 记录展示给用户的版本，`confirm` 只接受完全相同的版本。所有开始执行的命令都会再次检查确认门。

确认正文还会保存为 `tasks/<task-slug>/state/TASK.confirmed.md`。若工作开始后
`TASK.md` 被误改，可运行：

```text
qpres task restore-confirmed <slug>
```

worker 目录建立后，总体计划被冻结，不能悄悄改写再沿用旧审核记录。总体计划需要
实质变化时，应暂停当前任务并建立一个新的、重新确认的任务版本。

### 2.2 审核申请采用冻结快照

worker1 的审核申请包含：

- 当时的 Quarto 源文件快照；
- 实际生成的 HTML 与 PDF；
- worker1 渲染报告；
- worker1 对两个实际文档的检查记录；
- 源文件清单哈希与 TASK.md 确认哈希。

worker2 审核的是冻结快照，而不是仍可变化的工作目录。批准时，该快照再被复制为 worker2 的 approved source。

审核申请记录、HTML/PDF、渲染报告、批准记录和最终 release 记录都有相互对应的
SHA-256。发布时会重新检查文件哈希与基本 HTML/PDF 结构，而不是只相信一份写着
“成功”的报告。

### 2.3 单一来源、两种正式输出

每份课件默认使用一份 canonical `.qmd`：

- `revealjs`：用于授课的离线 HTML；
- `beamer`：备用 PDF。

必须分别渲染和检查。确实需要不同呈现时，使用 Quarto 的 `when-format` 条件块，不维护两套容易漂移的讲稿。

### 2.4 worker2 按需启动

“平时不动”没有实现为一个持续占用线程、消耗 token 的空闲 agent，而是实现为：主代理只有在 `qpres review request` 已生成有效请求后才 spawn `worker2`。这更接近实际需要，也减少成本与调度混乱。

### 2.5 三分钟监督

主代理在 worker 活跃期间必须至多每 180 秒运行：

```text
qpres supervise <slug> --record
```

它读取 UTC 日志并给出 `continue`、`inspect_and_steer`、`inspect_then_restart_if_unresponsive` 等建议。可另外启动报警器：

```text
.venv/bin/python scripts/run-supervision-watch.py <slug>
```

Windows：

```powershell
.venv\Scripts\python.exe scripts\run-supervision-watch.py <slug>
```

报警器不代替主代理判断；它只保证定时检查结果与报警文件被写入状态目录。

## 3. 环境要求

必须具备：

- Python 3.11 或更新版本；
- Codex CLI，并已完成登录；
- Quarto CLI；
- 可生成 Beamer PDF 的 LaTeX 环境，默认优先 XeLaTeX；
- `pdftotext`；
- Tesseract（只在扫描版/稀疏 PDF 需要 OCR 时必需）。

首次启动会自动建立 `.venv` 并安装 Python 依赖，包括 Jupyter、Matplotlib、NumPy、Pandas、Plotly、SciPy、SymPy、NetworkX、PDF 解析和 OCR 接口。Quarto、LaTeX、Poppler/Tesseract 属于系统级程序，不由 pip 可靠安装；`qpres doctor` 会明确列出缺项，Codex 可根据所在操作系统处理。

中文 Beamer 输出还需要可用的 CJK 字体。worker1 必须在本机实际渲染并解决字体问题；不要在模板里假定所有系统都有同一个字体名称。

Quarto 源目录不得含符号链接。需要的文件必须真正复制进 source tree，避免构建依赖
审查范围以外的路径，也避免无意把本机其他内容封存进审核快照。

## 4. 启动

### Windows PowerShell

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\start.ps1
```

也可双击或在命令行运行：

```bat
start.cmd
```

### Linux / macOS

```bash
chmod +x start.sh
./start.sh
```

这些默认启动器按项目要求执行，并启用严格配置检查：

```text
codex --strict-config --dangerously-bypass-approvals-and-sandbox --search ...
```

Codex 首次进入目录时若要求确认项目可信，请明确选择信任当前项目；否则它会跳过项目级 `.codex/` 配置，两个 custom agent 的模型、推理强度与角色文件都不会被载入。只应在你已经检查过本项目源码、并把它放入前述隔离环境后信任。

### 更安全的替代方式

Windows：

```powershell
.\start-safe.ps1
```

Linux / macOS：

```bash
./start-safe.sh
```

安全版使用 workspace-write sandbox 与按需批准。

## 5. 极重要的安全边界

无审批/无沙箱模式意味着 Codex 与它的 subagents 技术上可以访问当前操作系统账户能访问的一切。项目中的目录所有权、状态机、哈希和 `qpres audit` 能发现常见的越界与版本漂移，但它们不是操作系统级安全机制。

默认危险启动器应当只放在：

- 一次性 VM 或容器；
- 专用低权限账户；
- 只挂载本项目和必要参考资料的文件系统；
- 不包含 SSH 私钥、浏览器账户、云凭证和无关私人文件的环境。

详见 `docs/SECURITY.md`。

## 6. 目录结构

worker 目录只会在 TASK.md 通过确认门后出现。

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
    └── release.json
```

## 7. 手动检查项目

仅初始化 Python 环境：

```bash
python scripts/bootstrap.py
```

环境诊断：

```bash
.venv/bin/qpres doctor
```

Windows：

```powershell
.venv\Scripts\qpres.exe doctor
```

运行测试：

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check src tests scripts
```

## 8. 主要命令

```text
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

## 9. 参考文献处理

所有 worker 共享：

```text
tasks/<slug>/downloads/
```

PDF 处理顺序为：

1. Python 调用系统 `pdftotext -layout`；
2. 若失败或文本稀疏，以 `pypdf` 再提取；
3. 若仍稀疏且 OCR 模式为 `auto`，以 PyMuPDF 分页渲染，再调用 Tesseract；
4. 保存 UTF-8 文本、原件、SHA-256、来源与提取报告。

OCR 与 PDF 文本抽取不能可靠恢复数学公式和图表。worker 必须在涉及公式、图、页码或精确引文时回看原件。

## 10. 已知限制

1. Codex subagent 的 spawn、steer、stop、restart 仍由 Codex 会话本身执行；本项目提供强制指令、日志和检测工具，但不是一个独立的 Codex App Server 调度器。
2. 三分钟检查由 `AGENTS.md` 约束主代理，并由报警器辅助记录；若 Codex 进程本身崩溃，任何仓库内脚本都不能替它继续管理 agent。
3. 目录边界在危险模式下是可审计的工作约定，不是安全沙箱。
4. HTML 与 Beamer 的能力并不完全相同。项目优先保持同一教学内容，必要时使用条件内容；不强求动画在 PDF 中逐帧等价。
5. worker2 最终渲染阶段只做机械性处理，但它在批准前必须已经实际审阅 HTML/PDF；否则“最后不看内容”会把版面灾难带入交付件。
6. 当前版本在 worker 初始化后冻结总体 TASK.md；尚未实现能够判定既有审核是否仍然有效的“中途修改总体计划”迁移机制。

## 11. 配置位置

- 主代理规则：`AGENTS.md`
- 工作流说明：`docs/WORKFLOW.md`
- Codex 多代理配置：`.codex/config.toml`
- worker1：`.codex/agents/worker1.toml`
- worker2：`.codex/agents/worker2.toml`
- TASK 模板：`templates/TASK.template.md`
- worker 模板：`templates/TASK-worker-*.template.md`
- Quarto 模板：`templates/presentation.qmd`
- CLI 源码：`src/qpres/`
- 本次构建验证记录：`docs/VALIDATION.md`
