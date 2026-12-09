---
name: extract-procurement-ontology
description: 从采购履约制度、访谈、单据说明或业务案例中抽取对象、关系、派生概念、催交规则和人工确认动作。适用于解释或审阅 procurement_fulfillment 的 v1 定义、将新口径映射到现有 YAML、识别需要扩展的规则，并用订单行证据验证抽取结果。
---

# 从采购业务知识抽取履约本体

以[项目 v1 定义](../../ontology/procurement_fulfillment/v1.yaml)为结构基线。解释 v1 时给出业务依据与字段的对应关系；处理新材料时，分别标明材料明确提出的口径、沿用的 v1 约定和仍待澄清的部分。下列链接均相对本文件，命令在项目根目录执行。

## 从一句业务话还原可判定的规则

1. **找判定对象和业务键。** 问清“跟进哪一行”。供应商、采购订单、订单行、收货明细是对象；某个供应商名称、PO-102/10、GR-004 是实例；数量、日期和单位是属性。用数据集、订单号、行号定位订单行。即使订单头相同，也要把各行的收货分别归集。
2. **找关系的方向和依据。** 沿单据引用抽取 `PurchaseOrder.supplier_code → Supplier`、`OrderLine.order_no → PurchaseOrder`、`ReceiptLine.order_line_id → OrderLine`。最后一项是本体中的关联字段；CSV 用 `order_no + line_no` 指定来源订单行。实际记录能证明某次关联，关系的定义来自单据结构。[样例单据](../../fixtures/demo-01/)
3. **把业务动词拆成条件。** 对“到期还没交就催”，核对数量来源、统计时点、截止日是否包含当天、宽限期单位以及取消生效日。“到期”本身不能决定用 `>` 还是 `>=`。材料有歧义时说明两种解释会改变哪条边界用例；已有明确条件仍可先抽取。
4. **把资格和动作分别落位。** “可以催交”属于派生概念；“由采购员确认后建草稿”属于动作。写清目标、资格前置条件、权限和人工确认要求。一次样例中有人点击保存，只能证明该次操作，不能据此推导所有主体都有写权限。

## v1 业务知识如何落到文件

| 业务口径 | 本体字段及实现依据 |
| --- | --- |
| 欠量按订单行、截至统计日计算 | `concepts.outstanding_quantity.evaluator = ordered_minus_posted_receipts`。只计入过账日 ≤ 统计日的本行收货。欠量为 `max(订购量 − 已过账收货量, 0)`；超收时保留实际已收量。不同单位分别汇总。 |
| 承诺日当天仍可交付。超过截止日、有欠量且有效的订单行可催交 | `concepts.overdue_for_followup` 使用 `open_line_with_balance_after_deadline`，日期基准为 `promised_delivery_date`，v1 的 `grace_calendar_days` 为整数 0。截止日 = 承诺日 + 宽限自然日数。资格要求统计日 **严格晚于** 截止日，且欠量 > 0、整单和该行都未生效取消。 |
| 多个条件同时成立时，返回可复核的主原因 | `evaluator_revision: fulfillment_1` 指向判定实现。优先级为整单取消、行取消、已收齐、未过承诺日、宽限期内、逾期。取消日期 ≤ 统计日才生效；v1 的零宽限不会产生“宽限期内”。优先级由代码维护。[判定函数](../../backend/src/fulfillment/domain/evaluators/fulfillment_1.py) · [统计日快照](../../backend/src/fulfillment/application/queries.py) |
| 采购员确认后可保存跟进草稿 | `actions.create_followup_draft` 的 `subject` 为 `OrderLine`，`requires` 为 `overdue_for_followup`，`permission` 为 `procurement.followup.write`，`human_confirmation` 为 `true`。Agent 可以准备草稿；保存时服务端重新核对人类身份、归属、上下文和资格。[动作实现](../../backend/src/fulfillment/application/drafts.py) |

## 交付抽取结果

- **解释或评审**：针对每条关键规则给出“来源原文或出处 → 业务解释 → YAML 字段或计算函数 → 边界例”。只有概括而没有逐字原文时，注明是归纳。单据例子与制度条款分开引用。
- **起草候选定义**：从 v1 复制现有结构，仅把有依据的变化落入相应字段，并使用新的版本标识。例如“承诺日后再宽限两个自然日”对应 `grace_calendar_days: 2`；对象、关系、判定函数和动作沿用原定义。[已实现的 v2 对照](../../ontology/procurement_fulfillment/v2.yaml)
- **判断现有项目能否执行**：当前加载器校验固定的字段、实体与关系列表、函数名和修订号。涉及工作日历、退货冲销或新的动作时，交付业务草案，列出缺少的数据、计算或权限支持。页面上展示的“首次收齐日”等查询指标也应注明其代码来源。证据、假设和拟扩展字段放在随附说明中，保持可发布 YAML 符合加载器契约。发布、激活是独立操作。[定义加载与发布](../../backend/src/fulfillment/application/versions.py)

## 用同一行单据检验抽取

以 PO-102/10 为例，订购 80 件，承诺日为 2026-12-06；GR-004 在 12-06 收货 50 件。假设订单与该行均有效，核对以下结果。

| 统计日 | 规则 | 欠量 | 应得判定 |
| --- | --- | ---: | --- |
| 12-06 | v1 | 30 件 | 等于承诺日，`NOT_YET_DUE`（领域边界例） |
| 12-08 | v1 | 30 件 | 晚于 12-06，`OVERDUE` |
| 12-08 | v2 | 30 件 | 等于宽限截止日，`IN_GRACE_PERIOD` |
| 12-09 | v2 | 30 件 | 超过宽限截止日，`OVERDUE` |

12-06 用于手算或纯函数测试；固定数据集开放查询的日期为 12-08 至 12-09。再选一个可能推翻候选规则的用例，例如“已取消但仍欠货”或“收货在统计日之后”。对照既有版本时，可在已安装项目依赖的环境运行：

```powershell
uv run --project backend pytest backend/tests/test_fulfillment.py -q
```

基线测试验证现有 v1/v2。对新草案应另列可区分新旧口径的输入和期望结果。固定数据的独立答案见 [demo-01.json](../../backend/tests/expected/demo-01.json)。
