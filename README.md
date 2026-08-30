# Quarto Presentation Orchestrator 0.3

这是一个面向 Codex 的本地课件制作项目骨架。它使用 Markdown/Quarto 作为唯一内容源，生成自包含的 Reveal.js HTML 供课堂使用，再由 Playwright/Chromium 把同一份当前 HTML 打印成备用 PDF。

0.3 版把实际课件生产中积累的经验提升成了通用流程：按课次并行写作、结构化作者证据、五通道审核、固定三轮复审、终审后闭环、无截图的确定性版式检查、可恢复检查点，以及“二十分钟或一次交付”级别的主代理监督。

## 一开始会明确告诉用户的全局规则

创建 `TASK.md` 之前，主代理必须说明：

1. 每一份 presentation 都必须经过**恰好三轮实质审核**：初审全稿、增量复审、终审全稿。终审后还有一次作者修订与 closure，但 closure 不是第四轮审核。
2. **禁止生成或查看课件截图**，也禁止把 PDF 页面栅格化成 contact sheet 或交给视觉模型。版式检查只能使用 QMD、HTML DOM、computed styles、元素边界、浏览器错误与资源请求、PDF 对象结构和文本层。
3. 默认模型为 `gpt-5.6-sol`，默认推理强度为 `medium`。学术报告、研究级课程或其它困难内容，应在用户确认任务前建议改为 `high` 或 `xhigh`。用户选定的强度会写入执行策略，并在创建每个角色时显式传入；角色 TOML 不会把它重新钉死为 `medium`。若主代理自身也需提高强度，开始生产前应在当前 Codex 会话中用 `/model` 切换。
4. 课程的每个课次由一个独立的 lesson-author 处理；单次报告也可按逻辑章节拆分。多个 author 可以并行工作。
5. 用户可以选择 first-delivery pilot：先交付第一份课件并暂停，吸收反馈后再启动其余课件。

这些规则不是某一门课的临时约定，而是状态机和 skills 共同执行的全局规则。

## 角色结构

```text
planner / main agent
        │
        └── review-coordinator × 每份活跃 presentation
                  ├── lesson-author × 每个课次或报告章节（可并行）
                  ├── deck-integrator
                  ├── language specialist
                  ├── domain-accuracy specialist
                  ├── layout specialist
                  ├── pedagogy specialist
                  └── audience specialist
                           │
                    release-coordinator
```

- **planner**：访谈、总体规划、TASK 确认、任务拆分、激活策略、用户里程碑、跨角色争议。
- **lesson-author**：只负责一个课次/章节，并填写结构化教学模板。
- **deck-integrator**：把各课次统一成一份 canonical QMD，修复审核 finding，生成和自查 HTML/PDF。
- **specialist reviewers**：五个独立审核通道，只写自己的报告与结构化 findings。
- **review-coordinator**：负责日常监督、context bundle、finding registry、五通道汇总与三轮状态推进。
- **release-coordinator**：终审后只做 closure，建立只读 approved source，执行正式构建与发布。

项目采用按职责命名的逻辑角色，不使用编号式双角色命名。

## 安装与启动

需要：

- Python 3.11 或更高版本；
- Quarto CLI；
- Codex CLI；
- `pdftotext`；
- Playwright 匹配的 Chromium；
- 可选的 Tesseract，用于扫描型参考文献的 OCR fallback。

Linux/macOS：

```bash
chmod +x start.sh
./start.sh
```

Windows PowerShell：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\start.ps1
```

安全模式：

```bash
./start-safe.sh
```

或：

```powershell
.\start-safe.ps1
```

启动器建立 `.venv`、安装 Python 包、尝试安装项目专用 Chromium、运行诊断，然后启动 Codex。危险启动器按用户选定的模式绕过审批和沙箱；它只能放在外部隔离的 VM、容器或低权限账户中运行。仓库目录约定不是安全边界。

也可以手动执行：

```bash
python3 scripts/bootstrap.py
.venv/bin/qpres doctor --strict
.venv/bin/qpres browser status
```

## 从访谈到 TASK 确认

用户除题目之外都可以留空。主代理会询问：题目、听众、大纲、策略、参考文献、停止模式、first-delivery pilot、推理强度；课程还会询问课次与每次分钟数。分钟数只估计内容总量，不能机械地决定内容分段。

初始化示例：

```bash
qpres task init \
  --title "课程题目" \
  --kind course \
  --sessions 16 \
  --minutes 90 \
  --stop-mode all \
  --pilot-mode pause \
  --reasoning-effort medium \
  --max-parallel-lesson-authors 4 \
  --max-active-presentations 1
```

主代理完成：

```text
tasks/<slug>/TASK.md
tasks/<slug>/EXECUTION-POLICY.yaml
tasks/<slug>/REVIEW-PROFILE.yaml
tasks/<slug>/PRESENTATION-PLAN.yaml
```

然后：

```bash
qpres task present <slug>
```

它把具体路径告知用户并等待明确确认。用户要求修改时，主代理重新编辑并再次 `present`。只有确认当前展示的版本后才能：

```bash
qpres task confirm <slug>
qpres task gate <slug>
```

### 唯一的哈希规则

**项目只允许为顶层 `TASK.md` 生成、保存和检查确认哈希。**

其它任何文件——源文件、参考资料、审核请求、context bundle、finding、构建产物、approved source、release record、压缩包——都不得生成或检查哈希。审核边界由编号状态、复制到独立目录和只读权限表达。

## Presentation plan 与并行 author

`PRESENTATION-PLAN.yaml` 采用这样的结构：

```yaml
schema_version: 1
presentations:
  - id: p01
    title: 第一份课件
    lessons:
      - id: l01
        title: 第一课
      - id: l02
        title: 第二课
```

确认后执行：

```bash
qpres workflow init <slug>
```

每个 lesson-author 都得到自己的目录和：

```text
TASK-author.md
PEDAGOGY-MAP.md
EXAMPLE-MAP.md
TERMINOLOGY.md
SEMANTIC-OBJECTS.yaml
ASSET-INVENTORY.yaml
CHECKPOINT.json
source/lesson.qmd
```

这些不是形式化附件：

- pedagogy map 记录概念链、认知入口、听众收获、误解与恢复办法；
- example map 区分首次示范、辨析、反例、边界、迁移、应用和综合；
- semantic objects 统一公式、文字、图形中的对象、维数、坐标、单位与假设；
- asset inventory 记录教学目的、来源、许可与可复现生成方式；
- checkpoint 允许重启后从耐久进度继续。

完成一个课次：

```bash
qpres workflow lesson-complete <slug> \
  --presentation p01 \
  --lesson l01 \
  --summary "完成内容摘要"
```

所有课次完成后，presentation 进入 `integration_ready`。

## Canonical deck 与渲染

integrator 使用模块化源目录：

```text
integration/
├── TASK-integrator.md
├── source/
│   ├── presentation.qmd
│   ├── theme.scss
│   └── sections/
├── DECK-MANIFEST.yaml
├── SELF-CHECK.md
├── FEEDBACK-RESPONSE.md
├── CHANGED-SECTIONS.md
├── RELEASE-RETROSPECTIVE.md
├── CHECKPOINT.json
└── build/
```

`DECK-MANIFEST.yaml` 把 stable slide ID 与课次、概念链、例题、语义对象、资产和来源关联起来，并用于发现各张地图与 QMD 的漂移。

渲染：

```bash
qpres render <slug> --presentation p01 --stage integration --format both
```

实际链路只有：

```text
canonical QMD
   └── Quarto（执行一次）→ self-contained Reveal.js HTML
                                  └── Playwright/Chromium → PDF
```

不使用 Beamer、LaTeX、Marp，也不维护第二份课件源。浏览器打印时读取当前 HTML，并通过文件大小和修改时间检查打印期间没有发生写入；项目不会为 provenance 生成哈希。

随后执行无截图检查：

```bash
qpres inspect \
  --html tasks/<slug>/work/presentations/p01/integration/build/p01.html \
  --pdf tasks/<slug>/work/presentations/p01/integration/build/p01.pdf \
  --output tasks/<slug>/work/presentations/p01/integration/build/inspection-report-integration.json
```

审核申请要求实际 render report、inspection report、SELF-CHECK 和结构化作者证据均已完成。

## 固定三轮审核

### 1. Initial

五个通道都读取完整 deck；允许提出新 finding。

### 2. Incremental

每个原通道只能检查：

- 自己在初审中提出的所有 finding；
- 作者回应；
- `CHANGED-SECTIONS.md` 声明的修改；
- 直接依赖。

不能新增 finding ID，也不能遗漏本通道的任何初审 finding。

### 3. Final

五个通道重新阅读完整候选稿；允许提出新 finding，因为整合和修复可能产生新问题。

每个 finding 都包含 stable ID、severity、位置、问题、听众影响、验收标准和验证方法。review coordinator 维护 `finding-registry.yaml`，但不能削弱 specialist 的验收标准。

命令骨架：

```bash
qpres review request <slug> --presentation p01 --round initial
qpres review bundle <slug> --presentation p01 --request 1 --channel language
qpres review report ...
qpres review aggregate ...

qpres review request <slug> --presentation p01 --round incremental
# 五通道报告与 aggregate

qpres review request <slug> --presentation p01 --round final
# 五通道报告与 aggregate
```

## Terminal revision 与发布

终审 aggregate 后，integrator 做一次 terminal revision，并在 `FEEDBACK-RESPONSE.md` 中逐项回应三轮结束后仍未关闭的全部 findings；这可能包括增量复审后仍坚持的初审 finding。随后：

```bash
qpres review request <slug> --presentation p01 --round terminal
```

release coordinator 只验证这些仍未关闭 finding 的既有验收标准，不能提出新问题或启动第四轮审核：

```bash
qpres review close <slug> \
  --presentation p01 \
  --request 4 \
  --report TERMINAL-CLOSURE.md
```

它创建只读 approved source。正式构建与检查：

```bash
qpres render <slug> --presentation p01 --stage release --format both
qpres inspect \
  --html .../release/approved/build/p01.html \
  --pdf .../release/approved/build/p01.pdf \
  --output .../release/approved/build/inspection-report-release.json
qpres review finalize <slug> --presentation p01
```

如果正式构建暴露出需要语义改动的问题，必须：

```bash
qpres review reopen <slug> --presentation p01 --reason "..."
```

然后回到 terminal revision；不能在 approved source 中偷偷共同写作。

## 监督与暂停

review coordinator 在 lesson authors 启动前先启动，并负责活跃 presentation 内的日常监督、steering 和 checkpoint-based restart。它可以随时生成一份按角色、课次和审核通道拆分的耐久进度报告：

```bash
qpres supervise <slug> --coordinator --presentation p01 --record
```

主代理不再每三分钟介入，而是：

```bash
qpres supervise <slug> --wait --record --interval 1200
```

这个命令在以下条件中先发生者返回：

- 二十分钟过去；
- 一份 presentation 完成交付。

它只检查 active presentation，不会把尚未启动的后续课件误报为停滞。

暂停规则：

- `pilot_mode: pause`：第一份交付后暂停，等待用户反馈；
- `pilot_mode: continue`：不设第一份反馈门；
- `stop_mode: each`：每份交付后暂停；
- `stop_mode: all`：除 pilot gate 外持续执行到全部交付。

继续：

```bash
qpres task continue <slug>
```

## 共享参考文献

```bash
qpres reference ingest <slug> <本地文件或合法URL>
```

目录：

```text
downloads/
├── originals/
├── text/
├── metadata/
└── INDEX.md
```

PDF 先走 `pdftotext -layout`，必要时用 `pypdf`，仍然稀疏时才 OCR。OCR 对扫描型**参考文献**的临时页面渲染只用于提取文本，不等于允许课件截图审核。抽取文本只是检索层；公式、图、页码和准确引文必须回原件核对。

## 项目级 skills

```text
.agents/skills/
├── quarto-presentation-workflow/
├── presentation-authoring/
├── presentation-specialist-review/
├── presentation-review-coordination/
└── presentation-artifact-inspection/
```

五个 reviewer channel 的稳定规则位于：

```text
presentation-specialist-review/references/
├── language.md
├── domain_accuracy.md
├── layout.md
├── pedagogy.md
└── audience.md
```

任务 assignment 只写该课件特有的内容，避免重复复制长篇稳定规则。

结构化模板还包括 full/incremental/terminal 三种审核上下文。`schemas/` 中提供 finding、review request 与 deck manifest 的 JSON Schema 文档，便于其它工具理解记录格式；实际状态约束仍由 `qpres` 的运行时验证器执行。

## 其它工具

```bash
qpres workflow checkpoint ...     # 为 author、integrator、reviewer/coordinator 或 release 保存可恢复进度
qpres workflow heartbeat ...      # 记录角色进展
qpres token record ...             # 有精确数据时记录 token
qpres token report <slug>          # 按课件/角色/通道/轮次汇总
qpres review status <slug>
qpres audit <slug>
```

取不到精确 token 数据时记录为 unavailable，不猜测。

## 兼容性

0.3 使用新的角色与状态 schema。正在运行的旧双角色任务不应在审核中途自动迁移；应使用旧版本完成，或在 0.3 中创建一个新任务。这样避免把已发生的审核历史错误解释成新的三轮状态。

## 验证

开发测试共 **21 项**，覆盖：

- 顶层 TASK 精确确认门；
- 除 TASK 外无哈希字段/调用；
- 确认前不能初始化生产；
- 按课次建立并行 author 单元；
- 所有课次完成后才进入 integration；
- 固定 initial → incremental → final 顺序；
- 增量复审不得新增或遗漏初审 finding；
- terminal closure 不创建第四轮审核，并覆盖三轮后仍未关闭的全部 finding；
- 无截图 inspection 记录；
- Reveal.js → current HTML → Chromium PDF 渲染；
- 所有逻辑角色的耐久 checkpoint、review coordinator 的分角色详细监督，以及 main agent 的 first-delivery/active-only 二十分钟监督逻辑；
- reference、token、audit 和 release。

详见 `docs/VALIDATION.md`。
