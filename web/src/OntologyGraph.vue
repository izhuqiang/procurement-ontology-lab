<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, query, reasons, ApiError, type Evidence, type Line } from "./api";

import RelationNetwork from "./RelationNetwork.vue";

type Entity = "Supplier" | "PurchaseOrder" | "OrderLine" | "ReceiptLine";
interface Definition {
  entities: Entity[];
  relations: { from: Entity; to: Entity; field: string }[];
  concepts: {
    outstanding_quantity: { evaluator: string };
    overdue_for_followup: { evaluator: string; grace_calendar_days: number };
  };
  actions: { create_followup_draft: { subject: Entity; requires: string; human_confirmation: boolean } };
}
const names: Record<Entity, string> = {
  Supplier: "供应商", PurchaseOrder: "采购订单", OrderLine: "订单行", ReceiptLine: "收货明细",
};
const edges: Record<string, string> = {
  supplier_code: "向其采购", order_no: "归属订单", order_line_id: "计入此行",
};
const props = defineProps<{ dataset: string; day: string; version: string; initialTarget?:{order:string;line:number} }>();
defineEmits<{ inspect: [line: Line] }>();
const order = ref(props.initialTarget?.order ?? (props.dataset === "demo-01" ? "PO-102" : ""));
const lineNo = ref(props.initialTarget?.line ?? 10);
const target = ref({ order: order.value, line: lineNo.value });
const definition = ref<Definition>();
const evidence = ref<Evidence>();
const problem = ref("");
const schemaError = ref("");
watch(() => props.version, async (version, _, onCleanup) => {
  let current = true;
  onCleanup(() => { current = false; });
  definition.value = undefined;
  schemaError.value = "";
  try {
    const result = await api<Definition>("/versions/" + encodeURIComponent(version) + "/schema");
    if (current) definition.value = result;
  } catch (e) {
    if (current) schemaError.value = (e as Error).message;
  }
}, { immediate: true });
watch(() => [props.dataset, props.day, props.version, target.value] as const,
  async ([dataset, day, version, line], _, onCleanup) => {
    let current = true;
    onCleanup(() => { current = false; });
    evidence.value = undefined;
    problem.value = "";
    if (!line.order) return;
    try {
      const result = await api<Evidence>(
        "/orders/" + encodeURIComponent(line.order) + "/lines/" + line.line + "/explanation" +
        query({ dataset_id: dataset, as_of: day, version })
      );
      if (current) evidence.value = result;
    } catch (e) {
      if (current) problem.value = e instanceof ApiError && e.status === 404
        ? "当前范围内未找到这条订单行。" : (e as Error).message;
    }
}, { immediate: true });
const network = computed(() => {
  const e = evidence.value, schema = definition.value;
  if (!schema) return { nodes: [], edges: [] };
  const balance = e ? `${e.ordered_qty} − ${e.posted_qty} → ${e.outstanding_qty} ${e.unit}` : "订购量扣减已过账收货，最低为零。";
  const descriptors = {
    Supplier: {x:105,y:104,value:e?.supplier_name,detail:e ? e.supplier_name+" · "+e.supplier_code : "采购订单的供应商。"},
    PurchaseOrder: {x:270,y:153,value:e?.order_no,detail:e ? e.order_no+" · 整单取消日 "+(e.order_cancelled_on ?? "未登记") : "订单头关联供应商和采购员。"},
    OrderLine: {x:440,y:215,value:e && e.order_no+" / "+e.line_no,detail:e ? e.material_code+" · "+balance : "收货归属和催交判定的业务对象。"},
    ReceiptLine: {x:236,y:349,value:e && (e.receipts.length===1 ? e.receipts[0].receipt_no : e.receipts.length+" 笔收货"),detail:e ? e.receipts.map(r=>r.receipt_no+"/"+r.line_no+" · "+r.posted_on+" · "+r.qty+" "+r.unit).join("；") || "截至统计日尚无已过账收货。" : "通过订单行键关联已过账收货。"},
  };
  const fields: Partial<Record<Entity,Record<string,string>>> = {};
  if(e){
    const line=e.order_no+" / "+e.line_no;
    fields.Supplier={"供应商编码":e.supplier_code,"关联订单":e.order_no};
    fields.PurchaseOrder={"供应商":e.supplier_name,"当前订单行":line,"整单取消日":e.order_cancelled_on??"未登记"};
    fields.OrderLine={"物料":e.material_code,"订购量":e.ordered_qty+" "+e.unit,"已收量":e.posted_qty+" "+e.unit,"承诺日":e.promised_date};
    const receiptFields:Record<string,string>={"对应订单行":line,"供应商":e.supplier_name};
    if(e.receipts.length===1){
      const r=e.receipts[0];
      Object.assign(receiptFields,{"收货明细":r.receipt_no+"/"+r.line_no,"过账日期":r.posted_on,"收货数量":r.qty+" "+r.unit});
    } else {
      receiptFields["已过账收货"]=e.receipts.length+" 笔";
      for(const r of e.receipts)receiptFields[r.receipt_no+"/"+r.line_no]=r.posted_on+" · "+r.qty+" "+r.unit;
    }
    fields.ReceiptLine=receiptFields;
  }
  const nodes = schema.entities.map(id=>({id,label:names[id],kind:"business",...descriptors[id],fields:fields[id]}));
  const concepts = [
    {id:"delivery_performance",label:"交付",kind:"concept",x:500,y:75,
      value:e ? (e.first_fulfilled_on ? (e.fulfilled_on_time ? "按时交齐" : "迟交 "+e.delivery_delay_days+" 天") : "尚未收齐") : "按承诺日交齐",
      detail:"累计已过账收货首次达到订购量的日期，与订单承诺日比较。",
      fields:e ? {"承诺日":e.promised_date,"首次收齐日":e.first_fulfilled_on??"尚未收齐","最近收货日":e.last_receipt_on??"尚无收货","迟交天数":e.delivery_delay_days==null?"待收齐":e.delivery_delay_days+" 天"} : undefined},
    {id:"outstanding_quantity",label:"未收量",kind:"concept",x:507,y:373,value:e && e.outstanding_qty+" "+e.unit,detail:balance},
    {id:"overdue_for_followup",label:"资格",kind:"concept",x:676,y:226,value:e && reasons[e.reason],
      detail:"宽限 "+schema.concepts.overdue_for_followup.grace_calendar_days+" 天"+(e ? " · 截止 "+e.deadline+" · "+reasons[e.reason] : "")},
    {id:"create_followup_draft",label:"草稿",kind:"action",x:819,y:111,value:"创建催交草稿",detail:"目标为"+names[schema.actions.create_followup_draft.subject]+"，采购员确认时重新校验当前资格与权限。"},
  ];
  return {nodes:[...nodes,...concepts],edges:[
    ...schema.relations.map(r=>({from:r.from,to:r.to,label:edges[r.field]})),
    {from:"OrderLine",to:"delivery_performance",label:"按承诺日核对"},
    {from:"OrderLine",to:"outstanding_quantity",label:"订购量"},
    {from:"ReceiptLine",to:"outstanding_quantity",label:"扣减收货"},
    {from:"outstanding_quantity",to:"overdue_for_followup",label:"欠量条件"},
    {from:"OrderLine",to:"overdue_for_followup",label:"交期与状态"},
    {from:schema.actions.create_followup_draft.requires,to:"create_followup_draft",label:"资格前提"},
  ]};
});
</script>

<template>
  <section class="ontology" aria-label="本体知识图谱">
    <p v-if="schemaError" role="alert">{{ schemaError }}</p>
    <template v-if="definition">
      <div class="graph-heading">
        <div class="graph-title">
          <h2>采购履约关系网络</h2>
          <small>已发布定义 · {{ version }}</small>
        </div>
        <a class="case-entry" href="#cases">
          <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round">
            <path d="m2 7 8-4 8 4-8 4-8-4ZM2 10.5l8 4 8-4M2 14l8 4 8-4"/>
          </svg>
          浏览案例库
        </a>
      </div>
      <form class="graph-search" @submit.prevent="target = { order: order.trim(), line: lineNo }">
        <label>订单号<input v-model="order" required placeholder="输入订单号"></label>
        <label>行号<input v-model.number="lineNo" type="number" min="1" required></label>
        <button>查看实例</button>
      </form>
      <p v-if="problem" role="alert">{{ problem }}</p>
      <RelationNetwork :nodes="network.nodes" :edges="network.edges" />
      <div v-if="evidence" class="evidence-strip">
        <span>{{evidence.ordered_qty}} − {{evidence.posted_qty}} → {{evidence.outstanding_qty}} {{evidence.unit}}</span>
        <span>{{ reasons[evidence.reason] }} · 截止 {{evidence.deadline}}</span>
        <button class="link" @click="$emit('inspect', evidence)">查看单据证据</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.ontology {border:1px solid #c7d1c3;background:#fffef9;padding:clamp(16px,3vw,34px)}
.graph-heading,.graph-search {display:flex;gap:14px;flex-wrap:wrap;align-items:center}
.graph-heading {justify-content:space-between;margin-bottom:20px;padding-bottom:16px;border-bottom:1px solid #dce3d8}
.graph-title {display:grid;gap:2px}
.graph-title small {font-size:12px;color:#5b7065}
.case-entry,.case-entry:visited {display:inline-flex;align-items:center;gap:7px;padding:7px 12px;
  border:1px solid #bacdbf;border-radius:6px;background:#edf3eb;color:#22513f;
  font-size:14px;font-weight:600;text-decoration:none;white-space:nowrap}
.case-entry svg {width:17px;height:17px}
.case-entry:hover {background:#e0ecdf;border-color:#779c84}
.case-entry:active {background:#d5e6d6}
.case-entry:focus-visible {outline:3px solid #b47b38;outline-offset:3px}
.graph-heading h2 {font:600 24px/1.4 "SimSun",serif;margin:0}
@media(max-width:520px){.graph-heading{gap:10px}.graph-heading h2{font-size:20px}.case-entry{padding:8px 10px}}
.graph-search {align-items:end;margin-bottom:18px}
.graph-search input[type=number] {width:80px}
.evidence-strip {display:flex;align-items:center;flex-wrap:wrap;gap:18px;font-size:14px}
.evidence-strip button {margin-left:auto}
</style>
