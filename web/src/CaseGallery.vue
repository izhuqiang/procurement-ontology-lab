<script setup lang="ts">
import {computed, ref, watch} from "vue";
import RelationNetwork from "./RelationNetwork.vue";
import {api, query, reasons, type Evidence, type Line} from "./api";

const props = defineProps<{ day: string; version: string }>();
defineEmits<{inspect: [line: Line]; dayChange: [day: string]}>();
const cases: Record<string,string> = {
  JG: "分批交货与同单多行", YL: "超收与部分收货后取消", XY: "宽限期与整单取消",
};
const rows = ref<Evidence[]>([]);
const previous = ref<Evidence[]>([]);
const questions:Record<string,string>={
  JG:"最后一批轴承补齐后，这张订单按时交齐了吗？",
  YL:"钢带超收了多少？铜箔还有欠量，为什么不用催？",
  XY:"同一天换规则和隔天取消订单，分别会怎样影响催交？",
};
const supplier = ref("JG"), focus = ref(""), error = ref(""), loading = ref(false);
watch(() => [props.day,props.version] as const, async ([day,version],_,cleanup) => {
  let active = true;
  cleanup(() => {active=false});
  loading.value=true; error.value="";
  try {
    const read=(as_of:string)=>api<{items:Evidence[]}>("/case-network"+query({as_of,version}));
    const [data,prior]=await Promise.all([read(day),day==="2026-12-09"?read("2026-12-08"):Promise.resolve({items:[]})]);
    if(active){
      rows.value=data.items;
      previous.value=prior.items;
      if(!rows.value.some(r=>r.supplier_code===supplier.value))supplier.value=rows.value[0]?.supplier_code ?? "";
    }
  } catch(e) { if(active)error.value=(e as Error).message; }
  finally {if(active)loading.value=false}
},{immediate:true});
const groups=computed(()=>Array.from(new Map(rows.value.map(r=>[r.supplier_code,r.supplier_name])))
  .sort(([a],[b])=>a.localeCompare(b)));
const lines=computed(()=>rows.value.filter(r=>r.supplier_code===supplier.value)
  .sort((a,b)=>a.order_no.localeCompare(b.order_no)||a.line_no-b.line_no));
const key=(r:Line)=>r.order_no+"/"+r.line_no;
const selected=computed(()=>lines.value.find(r=>key(r)===focus.value) ?? lines.value[0]);
const priorByKey=computed(()=>new Map(previous.value.map(r=>[key(r),r])));
const snapshots=computed(()=>selected.value ? [priorByKey.value.get(key(selected.value)),selected.value].filter((r):r is Evidence=>!!r) : []);
function delivery(line:Evidence){
  if(!line.first_fulfilled_on) return "尚未收齐";
  return line.fulfilled_on_time ? "按时交齐" : "迟交 "+line.delivery_delay_days+" 天";
}
interface Node {id:string;label:string;value:string;detail:string;kind:string;x:number;y:number;changed?:boolean}
const network=computed(()=>{
  const nodes:Node[]=[],edges:{from:string;to:string;label:string}[]=[];
  const targets:Record<string,string>={};
  const orders=new Map<string,number[]>();
  let top=36;
  for(const line of lines.value){
    const span=258;
    const y=top+span/2, id=key(line);
    const before=priorByKey.value.get(id);
    top+=span;
    const ys=orders.get(line.order_no) ?? [];
    ys.push(y); orders.set(line.order_no,ys);
    nodes.push({id,label:"订单行",value:id,kind:"business",x:435,y,
      changed:!!before && before.outstanding_qty!==line.outstanding_qty,
      detail:line.material_code+" · 订购 "+line.ordered_qty+" "+line.unit+" · 承诺 "+line.promised_date+" · 未收 "+line.outstanding_qty+" "+line.unit});
    edges.push({from:id,to:line.order_no,label:"归属"});
    targets[id]=id;
    const state="state/"+id;
    nodes.push({id:state,label:"判定",value:reasons[line.reason],kind:"concept",x:595,y:y+47,
      changed:!!before && before.reason!==line.reason,
      detail:"未收 "+line.outstanding_qty+" "+line.unit+" · 截止 "+line.deadline+" · "+reasons[line.reason]});
    edges.push({from:id,to:state,label:"推导"}); targets[state]=id;
    const performance="delivery/"+id;
    nodes.push({id:performance,label:"交付",value:delivery(line),kind:"concept",x:595,y:y-69,
      changed:!!before && before.first_fulfilled_on!==line.first_fulfilled_on,
      detail:"承诺日 "+line.promised_date+" · 首次收齐日 "+(line.first_fulfilled_on??"尚未收齐")});
    edges.push({from:id,to:performance,label:"按承诺日核对"}); targets[performance]=id;
    line.receipts.forEach((r,i)=>{
      const rid=r.receipt_no+"/"+r.line_no;
      nodes.push({id:rid,label:"收货",value:r.receipt_no,kind:"business",x:826,
        y:y-82+i*83,changed:!!before && r.posted_on>before.as_of,
        detail:rid+" · "+r.posted_on+" 过账 "+r.qty+" "+r.unit+" · 对应 "+id});
      edges.push({from:rid,to:id,label:r.qty+" "+r.unit}); targets[rid]=id;
    });
  }
  const mid=(top+36)/2;
  for(const [id,ys] of orders){
    const line=lines.value.find(r=>r.order_no===id)!;
    nodes.push({id,label:"采购单",value:id,kind:"business",x:243,y:(ys[0]+ys[ys.length-1])/2,
      detail:id+" · "+ys.length+" 条订单行 · 整单取消日 "+(line.order_cancelled_on??"未登记")});
    edges.push({from:id,to:"supplier",label:"向其采购"});
  }
  if(lines.value.length)nodes.push({id:"supplier",label:"供应商",value:lines.value[0].supplier_name,
    kind:"business",x:78,y:mid,detail:lines.value[0].supplier_name+" · "+orders.size+" 张采购订单"});
  return {nodes,edges,targets,height:top+50};
});
</script>
<template>
  <section class="gallery" aria-label="履约案例库">
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="loading">正在读取履约案例…</p>
    <p v-if="!loading && !error && !groups.length">当前账号没有可查看的扩展案例。</p>
    <div v-if="groups.length" v-show="!loading && !error">
      <div class="case-picks">
        <button v-for="[code,name] in groups" :aria-pressed="supplier===code" @click="supplier=code;focus=''">
          <small>{{name}}</small><strong>{{cases[code]}}</strong>
        </button>
      </div>
      <article v-if="selected" class="case-review">
        <h2>{{questions[supplier]}}</h2>
        <div class="review-heading"><strong>{{key(selected)}} · {{selected.material_code}}</strong>
          <button v-if="day==='2026-12-08'" @click="$emit('dayChange','2026-12-09')">查看次日变化 →</button>
          <button v-else @click="$emit('dayChange','2026-12-08')">返回 12 月 8 日</button></div>
        <div class="snapshots"><div v-for="s in snapshots" :key="s.as_of">
          <small>{{s.as_of}} · {{s.version}}</small>
          <b>已收 {{s.posted_qty}} / {{s.ordered_qty}} {{s.unit}}</b>
          <span>欠 {{s.outstanding_qty}} {{s.unit}} · {{reasons[s.reason]}}</span>
          <span>承诺 {{s.promised_date}} · {{delivery(s)}}</span>
          <span v-if="s.first_fulfilled_on">首次收齐 {{s.first_fulfilled_on}}</span>
        </div></div>
      </article>
      <RelationNetwork :key="supplier" :nodes="network.nodes" :edges="network.edges"
        :canvas-height="network.height" initial-node="supplier"
        @select="id=>{if(network.targets[id])focus=network.targets[id]}" />
      <div v-if="selected" class="evidence-strip">
        <strong>{{key(selected)}} · {{selected.material_code}}</strong>
        <span>订购 {{selected.ordered_qty}}，已收 {{selected.posted_qty}}，未收 {{selected.outstanding_qty}} {{selected.unit}}</span>
        <button class="link" @click="$emit('inspect',selected)">查看该行证据</button>
      </div>
    </div>
  </section>
</template>
<style scoped>
.case-picks,.evidence-strip {display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:12px 0}
.case-picks button {flex:1;min-width:165px;text-align:left;padding:11px 16px}
.case-picks small,.case-picks strong {display:block}
.case-picks button[aria-pressed=true] {border-color:#285a44;background:#e4eee2}
.evidence-strip {font-size:14px}.evidence-strip button {margin-left:auto}
.case-review{margin:20px 0;padding:18px 20px;border-left:3px solid #387259;background:#fffef8}
.case-review h2{font-size:21px;margin:0 0 10px}.review-heading,.snapshots{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.review-heading{justify-content:space-between}.snapshots{align-items:stretch;margin-top:12px}
.snapshots>div{display:grid;flex:1;min-width:190px;padding:12px 15px;border:1px solid #d0dacb;border-radius:5px}
.snapshots span{font-size:14px}
</style>
