# 采购履约本体实验室

一张采购订单昨天还需要催交，今天为什么移出了清单？可能是供应商补齐了货，也可能是规则给了两天宽限期。这个项目把**原始单据、规则版本和判定结果**放在同一张可交互的知识图谱里，让采购员可以从一个结论追溯到具体的订单行和收货凭证。

项目使用虚构采购数据，在本地运行。采购工作台和 MCP 客户端共享同一套判定逻辑。采购员可以确认并保存催交草稿；演示流程的终点是写入本机数据库。

![订单行 PO-102/10 的履约图谱，展示供应商、收货凭证、交付表现、欠量与催交资格之间的关系](docs/images/ontology-network.png)

[快速开始](#快速开始) · [演示案例](#演示案例) · [本体与计算口径](#本体与计算口径) · [MCP 接入](#mcp-接入) · [开发与验收](#开发与验收)

## 快速开始

以下命令适用于 **Windows PowerShell**。准备 Git、uv、Node.js 22 LTS 和 npm。后端要求 Python 3.11 或更高版本，建议使用 3.12，可用 `uv python install 3.12` 安装。[uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 下载](https://nodejs.org/en/download)

**1. 克隆仓库并初始化。** 从本仓库 GitHub 页面的 **Code → HTTPS** 复制地址，替换下面的 `<仓库地址>`。后续命令均在含有 `backend/`、`web/` 和 `scripts/` 的项目根目录执行。

```powershell
git clone <仓库地址> procurement-ontology-lab
cd procurement-ontology-lab
.\scripts\bootstrap.ps1
```

脚本按锁文件安装依赖、执行 Alembic 迁移，导入两份数据集并发布 v1、v2。新数据库的业务日为 **2026-12-08**，默认数据集为 `demo-01`，活跃规则为 **v1**。重复初始化会校验内容摘要并保留已有草稿和当前环境。

**2. 启动后端和工作台。** 在项目根目录打开两个 PowerShell 终端，各执行一条命令并保持运行。

```powershell
# 终端 A · FastAPI 与 MCP
uv run --project backend uvicorn fulfillment.main:app --host 127.0.0.1 --port 8000
```

```powershell
# 终端 B · Vue 工作台
npm.cmd --prefix web run dev
```

**3. 使用采购员身份登录。** 在第三个终端生成登录码，把输出粘贴到工作台的「一次性登录码」输入框。登录码可用一次，有效期 5 分钟；登录后会话有效期为 8 小时。[打开本地工作台](http://127.0.0.1:5173/)

```powershell
uv run --project backend fulfillment login-code --subject buyer-01
```

首次登录后，选择 **2026-12-08 / v1**，待催交清单应显示 **4 行、110 件**。点击 PO-101/10，可看到同一行订购 100 件，两笔收货分别为 40 件和 30 件，尚欠 30 件。

## 演示案例

### 固定采购事实，比较两个规则版本

在「版本对比」选择 2026-12-08、v1 和 v2。**PO-102/10** 的承诺日是 12 月 6 日，订购 80 件，GR-004 收货 50 件。两版都算出欠量 30 件。v1 的截止日是 12 月 6 日，v2 的截止日是 12 月 8 日，统计日当天仍在宽限期内。这一行解释了清单总量的全部差异。

| 数据集 | 统计日 | 规则 | 候选订单行 | 待催交量 |
| --- | --- | --- | ---: | ---: |
| demo-01 | 2026-12-08 | v1 | 4 | 110 件 |
| demo-01 | 2026-12-08 | v2 | 3 | 80 件 |
| demo-01 | 2026-12-09 | v2 | 2 | 60 件 |

回到「待催交清单」，选择 **2026-12-08 / v1**，找到 PO-102/10，点击该行的「查看图谱」。页面会带入订单行、统计日和版本。单击 GR-004 可查看过账日期、数量及关联订单行；也可以拖动节点、平移或缩放图谱。[本体知识图谱](http://127.0.0.1:5173/#ontology) · [独立验收答案](backend/tests/expected/demo-01.json)

### 固定规则，追踪次日发生的业务变化

「履约案例库」使用独立数据集 `cases-01`，包含 3 家供应商、6 张订单、9 条订单行、10 笔收货。从 12 月 8 日点击「查看次日变化」，金色外圈标出变化的节点，点击节点可以核对原始凭证。[打开本地案例库](http://127.0.0.1:5173/#cases)

| 案例 | 可以用单据回答的问题 |
| --- | --- |
| 嘉工传动 · 分批补齐 | PO-201/10 订购 120 套轴承，承诺 12 月 4 日交付。12 月 8 日已收 85 套，次日凭 GR-203 补齐 35 套。这时清单判定为「已收齐」，交付表现仍为「迟交 5 天」。 |
| 云岭金属 · 超收与取消 | 钢带订购 1,000 千克，实际入账 1,030 千克，未收量为零。另一行铜箔订购 300 千克、已收 80 千克，行取消后仍可解释 220 千克的差额。 |
| 星源电气 · 宽限期与整单取消 | 12 月 8 日切换规则，观察继电器的催交资格；再切换到 12 月 9 日，核对另一张接触器订单生效的整单取消事件。 |

### 从建议到人工确认

用 `buyer-01` 在当前业务日和活跃版本下打开符合条件的订单行，点击「准备催交草稿」，编辑后保存。服务端重新检查订单归属、规则版本、业务日及当前资格，将正文、证据快照和创建审计一并提交。同一请求重试会返回原草稿，同一数据集的同一行在同一业务日最多保存一份草稿。

要复现版本冲突，可先在 12 月 8 日以 v1 预览 PO-102/10，另开无痕窗口用 `admin-01` 激活 v2，再回到旧确认页提交。页面保留已编辑正文，并展示新的宽限期依据。工作台上切换**查询版本**用于历史复盘；管理员点击**激活所选版本**才会改变保存草稿时使用的规则。

## 本体与计算口径

**供应商、采购订单、订单行、收货明细**构成对象模型。订单归属供应商，订单行归属订单，每笔收货精确关联一条订单行。判定和动作的业务目标由数据集、订单号、行号共同确定。

YAML 定义对象、关系、派生概念、规则参数及草稿动作所需权限。发布时校验字段和计算函数，保存规范化内容及摘要。历史查询按指定版本重放；工作台、REST 和 MCP 均从后端读取结果。[v1 定义](ontology/procurement_fulfillment/v1.yaml) · [v2 定义](ontology/procurement_fulfillment/v2.yaml) · [判定函数](backend/src/fulfillment/domain/evaluators/fulfillment_1.py)

| 业务概念 | 计算口径 |
| --- | --- |
| 已收量、未收量 | 累计统计日当天及之前已过账的收货。未收量为 `max(订购量 − 已收量, 0)`，保留实际超收数量，按单位分别汇总。 |
| 截止日与催交资格 | 截止日为承诺日加宽限自然日数。订单和行仍有效、尚有欠量且统计日**晚于**截止日时进入催交清单。 |
| 首次收齐日与迟交天数 | 累计收货首次达到订购量的日期为首次收齐日。与承诺日比较，提前或当日收齐记 0 天；截至统计日尚未收齐时保留空值。 |
| 催交逾期天数 | 对当前候选行，从规则截止日计算到统计日。清单支持按此字段排序，并展示最近收货日。 |

首版支持正向收货、行取消和整单取消，使用自然日和单据原始单位。演示数据均为虚构记录。退货冲销、交期变更历史、工作日历、单位换算及真实 ERP 同步属于后续扩展范围。

### 让 Agent 从业务材料抽取规则

项目根目录的 [extract-procurement-ontology Skill](skills/extract-procurement-ontology/SKILL.md) 给出了从业务原文到 YAML 字段、判定函数和验收用例的映射。可直接把下面的请求交给能读取仓库的 Agent：

> 请读取 `skills/extract-procurement-ontology/SKILL.md`。采购员提出“承诺日后再宽限两个自然日，仍欠货才跟进”。请对照 v1 抽取规则，指出哪些字段需要改变，用 PO-102/10 验证宽限期最后一天和次日的判定。

## 演示账号

使用快速开始中的 `login-code --subject` 命令更换账号。

| 身份 | 数据范围与操作 |
| --- | --- |
| `buyer-01` | 两个演示数据集的样例采购员。可查本人订单、准备并确认草稿。 |
| `buyer-02` | 第二名采购员，用于验证订单归属隔离。固定样例均归属第一名采购员。 |
| `reviewer-01` | 只读评审，可核对单据、证据和版本差异。 |
| `admin-01` | 版本管理员，可发布定义、激活版本及切换演示上下文。 |
| 采购员委托的 Agent | 通过 MCP 继承对应采购员的可见范围，提供查询及草稿预览，保存操作由人类会话完成。 |

## REST 与 MCP 接入

后端同时提供 FastAPI 和 Streamable HTTP MCP。网页通过 Vite 的同源代理访问 REST，使用会话 Cookie 和 `X-CSRF-Token`；MCP 端点使用单独的 Bearer 令牌。

**REST** 的业务前缀为 `/api/v1/fulfillment`。主要读入口包括 `GET /context`、`/candidates`、`/order-lines`、`/comparisons`、`/case-network` 及单行 `/explanation`。例如，下列路径查询默认样例中的收货与判定依据，需先建立网页会话。完整请求模型、路径和方法见本地接口文档。[Swagger UI](http://127.0.0.1:8000/docs)

```text
GET /api/v1/fulfillment/orders/PO-102/lines/10/explanation?dataset_id=demo-01&as_of=2026-12-08&version=v2
```

### MCP 接入

在项目根目录签发有效期为 1 小时的采购员令牌。在能读取该环境变量的 MCP 客户端中配置服务地址 `http://127.0.0.1:8000/mcp/`，并按该客户端支持的方式将变量写入 `Authorization: Bearer …` 请求头。[客户端配置示例](examples/mcp-client.json)

```powershell
$env:FULFILLMENT_AGENT_TOKEN = uv run --project backend fulfillment agent-token --subject buyer-01
```

| 工具 | 返回内容 |
| --- | --- |
| `get_fulfillment_schema` | 已发布定义、可读版本和调用上下文，可作为首次调用。 |
| `list_followup_candidates` | 当前主体可见的候选行、数量和供应商分组。 |
| `explain_order_line` | 指定订单行的收货凭证、欠量、截止日和主原因。 |
| `compare_rule_versions` | 同一统计日的新增、移除及持续候选情况。 |
| `prepare_followup_draft` | 草稿建议、业务证据和工作台确认链接。 |

可以让客户端尝试：“比较 demo-01 在 2026-12-08 的 v1 和 v2，指出哪一行移出清单，并引用该行的收货凭证。”

## 项目结构

```text
backend/
  src/fulfillment/    FastAPI、MCP、CLI、应用服务与领域判定
  migrations/         Alembic 迁移与 SQLite 约束
  tests/              规则、权限、事务、并发和独立验收答案
web/
  src/                Vue 3 + TypeScript 工作台与交互图谱
  tests/              Playwright 浏览器验收
ontology/             可发布的 YAML 本体定义
fixtures/             demo-01、cases-01 的清单和原始 CSV
examples/             MCP 客户端配置示例
scripts/              Windows 初始化与完整验收脚本
.github/workflows/    GitHub Actions 工作流
```

查询路径为 **页面或 MCP → 身份与订单范围 → 应用服务 → SQLite 单据快照与已发布规则 → 行级证据**。写操作使用短事务，核验上下文修订号和激活序号；数据库唯一约束处理草稿重复创建。[查询实现](backend/src/fulfillment/application/queries.py) · [草稿事务](backend/src/fulfillment/application/drafts.py)

## 配置与数据维护

配置通过进程环境变量传入。启动后端、生成凭据和运行迁移的终端应指向同一数据库。[配置示例](.env.example)

| 环境变量 | 默认值或用途 |
| --- | --- |
| `FULFILLMENT_DB_PATH` | `var/fulfillment.sqlite3`，相对路径按项目资源根目录解析。 |
| `FULFILLMENT_ROOT` | 默认从源码推导项目根目录，用于定位规则、样例和迁移。 |
| `FULFILLMENT_WEB_ORIGIN` | `http://127.0.0.1:5173`，登录时校验浏览器来源。 |
| `FULFILLMENT_API` | `http://127.0.0.1:8000`，Vite 启动时使用的后端代理目标。 |

**检查当前状态。** 下列命令输出数据集、业务日、活跃版本、当前序号及摘要。

```powershell
uv run --project backend fulfillment status
```

**导入自己的样例。** 参照固定数据集准备 `manifest.yaml` 和四份 CSV，使用新的数据集标识。导入时校验日期、单位、数量及父子引用，整批成功后封存。管理员可通过 `PUT /context` 切换数据集和业务日。新增宽限策略可从已有 YAML 派生新版本，经 `POST /versions` 发布后由管理员激活。[数据集样例](fixtures/demo-01/) · [定义发布实现](backend/src/fulfillment/application/versions.py)

```powershell
uv run --project backend fulfillment import-dataset <数据集目录>
```

**备份和恢复。** 停止后端后，可用 SQLite backup API 为默认库生成一致副本。为目标选择新的文件名，在副本上迁移并核对状态，再用同一环境变量启动后端检查已知草稿。

```powershell
uv run --project backend python -c "import sqlite3; a=sqlite3.connect('file:var/fulfillment.sqlite3?mode=ro',uri=True); b=sqlite3.connect('var/restore-copy.sqlite3'); a.backup(b); b.close(); a.close()"
$env:FULFILLMENT_DB_PATH = 'var/restore-copy.sqlite3'
uv run --project backend fulfillment migrate
uv run --project backend fulfillment status
```

## 开发与验收

从项目根目录运行完整验收。脚本使用临时 SQLite 库，执行初始化、pytest、Vue 类型检查、生产构建及真实 Chromium 端到端测试；浏览器验收使用端口 **15173** 和 **18000**。首次执行会下载 Chromium。

```powershell
.\scripts\verify.ps1
```

完成初始化后，也可以单独运行后端测试或前端构建。

```powershell
uv run --project backend pytest backend/tests -q
npm.cmd --prefix web run build
```

推送或提交 Pull Request 后，GitHub Actions 在 Windows runner 上执行同一份验收脚本。浏览器验收覆盖 MCP 与 REST 结果对齐、不同账号的可见范围、图谱节点交互、日期对照、版本切换后的确认冲突和草稿重放。浏览器失败时可查看 `web/test-results/` 中的跟踪文件。[CI 工作流](.github/workflows/ci.yml) · [浏览器验收用例](web/tests/workbench.spec.ts)

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 工作台能打开，登录时报来源错误 | 使用启动说明中的 `http://127.0.0.1:5173`。如改用其他主机名或端口，同步设置后端的 `FULFILLMENT_WEB_ORIGIN` 并重启。 |
| 登录码无效或已过期 | 为目标账号重新执行 `login-code`，并确认 CLI 和后端使用相同的 `FULFILLMENT_DB_PATH`。 |
| 后端存活，但就绪检查失败 | 在目标库上执行 `fulfillment migrate` 和 `fulfillment init-demo`，两条命令均加前缀 `uv run --project backend`。检查返回的错误码和请求 ID。[存活检查](http://127.0.0.1:8000/health/live) · [就绪检查](http://127.0.0.1:8000/health/ready) |
| 登录后清单为空，或没有保存入口 | 先用 `buyer-01` 验证固定样例，再核对统计日、规则、订单归属和当前资格。评审与管理员账号用于只读核对或管理环境。 |
| 需要重新演示初始状态 | 把 `FULFILLMENT_DB_PATH` 指向新的 SQLite 文件，重新初始化。原库可继续用于复盘草稿。 |
