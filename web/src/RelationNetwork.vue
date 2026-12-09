<script setup lang="ts">
import { computed, ref } from "vue";

interface Point { x: number; y: number }
interface Node extends Point { id: string; label: string; value?: string; kind: string; detail: string; fields?: Record<string,string>; changed?: boolean }
interface Edge { from: string; to: string; label: string }
const props = defineProps<{ nodes: Node[]; edges: Edge[]; canvasHeight?: number; initialNode?: string }>();
const emit = defineEmits<{ select: [id: string] }>();
const svg = ref<SVGSVGElement>();
const card = ref<{left:number; top:number}>();
const offsets = ref<Record<string, Point>>({});
const selected = ref(props.initialNode ?? "OrderLine");
const zoom = ref(1);
const pan = ref<Point>({x: 0, y: 0});
const width = 940, height = computed(() => props.canvasHeight ?? 485);
const layout = computed(() => Object.fromEntries(props.nodes.map(n => {
  const d = offsets.value[n.id];
  return [n.id, {...n, x: n.x + (d?.x ?? 0), y: n.y + (d?.y ?? 0)}];
})));
const detail = computed(() => layout.value[selected.value] ?? layout.value.OrderLine);
function radius(id: string) { return id === "OrderLine" ? 40 : 26; }
const lines = computed(() => props.edges.flatMap(e => {
  const a = layout.value[e.from], b = layout.value[e.to];
  if (!a || !b) return [];
  const dx = b.x-a.x, dy = b.y-a.y, length = Math.hypot(dx,dy) || 1;
  const ux = dx/length, uy = dy/length;
  return [{...e, x1:a.x+ux*(radius(a.id)+3), y1:a.y+uy*(radius(a.id)+3),
    x2:b.x-ux*(radius(b.id)+7), y2:b.y-uy*(radius(b.id)+7),
    mx:(a.x+b.x)/2, my:(a.y+b.y)/2-7}];
}));
function point(evt: MouseEvent): Point {
  const p = new DOMPoint(evt.clientX, evt.clientY).matrixTransform(svg.value!.getScreenCTM()!.inverse());
  return {x:p.x,y:p.y};
}
function scale(factor: number, anchor: Point = {x:width/2,y:height.value/2}) {
  card.value=undefined;
  const next = Math.max(.5, Math.min(3, zoom.value*factor));
  const ratio = next/zoom.value;
  pan.value = {x:anchor.x-(anchor.x-pan.value.x)*ratio,y:anchor.y-(anchor.y-pan.value.y)*ratio};
  zoom.value = next;
}
function reset() { card.value=undefined; zoom.value=1; pan.value={x:0,y:0}; offsets.value={}; }
let drag: {pointer:number; id?:string; start:Point; original:Point; moved:boolean} | undefined;
function start(evt: PointerEvent, id?: string) {
  if (evt.button !== 0 || drag) return;
  card.value=undefined;
  drag = {pointer:evt.pointerId,id,start:point(evt),moved:false,original:id ? offsets.value[id] ?? {x:0,y:0} : pan.value};
  svg.value!.setPointerCapture(evt.pointerId);
}
function move(evt: PointerEvent) {
  if (!drag || drag.pointer!==evt.pointerId) return;
  const p=point(evt), divisor=drag.id ? zoom.value : 1;
  if(!drag.moved && Math.hypot(p.x-drag.start.x,p.y-drag.start.y)<4) return;
  drag.moved=true;
  const pos={x:drag.original.x+(p.x-drag.start.x)/divisor,y:drag.original.y+(p.y-drag.start.y)/divisor};
  if (drag.id) offsets.value[drag.id]=pos;
  else pan.value=pos;
}
function end(evt: PointerEvent) {
  if(drag?.pointer!==evt.pointerId)return;
  if(evt.type==="pointerup" && drag.id && !drag.moved) openCard(drag.id);
  drag=undefined;
}
function openCard(id: string) {
  const n=layout.value[id], view=svg.value;
  if(!n || !view)return;
  selected.value=id;
  emit("select",id);
  const rect=view.getBoundingClientRect();
  const anchor=new DOMPoint(n.x*zoom.value+pan.value.x,n.y*zoom.value+pan.value.y)
    .matrixTransform(view.getScreenCTM()!);
  const x=anchor.x-rect.left, y=anchor.y-rect.top;
  const cardWidth=Math.min(280,rect.width-16);
  const left=x+38+cardWidth<=rect.width-8 ? x+38 : x-cardWidth-38;
  card.value={left:Math.max(8,Math.min(left,rect.width-cardWidth-8)),top:Math.max(8,Math.min(y-28,rect.height-205))};
}
function closeCard() {
  card.value=undefined;
  svg.value?.querySelector<SVGElement>('[aria-pressed="true"]')?.focus();
}
</script>
<template>
  <div class="network" @keydown.esc="closeCard">
    <div class="tools"><button aria-label="缩小图谱" @click="scale(1/1.25)">−</button><output>{{Math.round(zoom*100)}}%</output>
      <button aria-label="放大图谱" @click="scale(1.25)">＋</button><button @click="reset">复位</button></div>
    <svg ref="svg" :viewBox="'0 0 '+width+' '+height" aria-label="采购履约关系网络"
      @pointerdown="start($event)" @pointermove="move" @pointerup="end" @lostpointercapture="end"
      @wheel.prevent="scale($event.deltaY<0 ? 1.12 : 1/1.12, point($event))">
      <defs><marker id="edge-tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0 0 L8 4 L0 8" fill="#78918a"/></marker></defs>
      <g :transform="'translate('+pan.x+' '+pan.y+') scale('+zoom+')'">
        <g v-for="l in lines" :key="l.from+'-'+l.to" class="wire">
          <line :x1="l.x1" :y1="l.y1" :x2="l.x2" :y2="l.y2" marker-end="url(#edge-tip)"/>
          <text :x="l.mx" :y="l.my">{{l.label}}</text>
        </g>
        <g v-for="n in layout" :key="n.id" :transform="'translate('+n.x+' '+n.y+')'" :class="['vertex',n.kind,{changed:n.changed}]"
          tabindex="0" role="button" :aria-label="n.id+' '+n.label+' '+(n.value??'')" :aria-pressed="detail?.id===n.id"
          @pointerdown.stop="start($event,n.id)" @click="!$event.detail && openCard(n.id)"
          @keydown.enter.prevent="openCard(n.id)" @keydown.space.prevent="openCard(n.id)">
          <circle class="halo" :r="radius(n.id)+6"/>
          <circle class="core" :r="radius(n.id)"/>
          <text class="type" y="5">{{n.label}}</text>
          <text class="value" :y="radius(n.id)+22">{{n.value}}</text>
        </g>
      </g>
    </svg>
    <section v-if="card && detail" class="node-card" role="region" aria-label="节点详情"
      :style="{left:card.left+'px',top:card.top+'px'}" aria-live="polite">
      <button class="close-card" aria-label="关闭节点详情" @click="closeCard">×</button>
      <small>{{detail.label}}</small>
      <h3>{{detail.value || detail.label}}</h3>
      <dl v-if="detail.fields">
        <template v-for="(value,label) in detail.fields" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></template>
      </dl>
      <p v-else>{{detail.detail}}</p>
    </section>
    <div class="legend"><span>业务对象</span><span>派生概念</span><span v-if="nodes.some(n => n.kind === 'action')">受控动作</span><b v-if="nodes.some(n=>n.changed)">金色外圈 · 较前日变化</b></div>
  </div>
</template>
<style scoped>
.network{position:relative;isolation:isolate;background-color:#f4f7f1;background-image:radial-gradient(#c5d3c7 1px,transparent 1px);background-size:17px 17px;border:1px solid #c4d1c3;border-radius:6px;overflow:hidden}
.node-card{position:absolute;z-index:2;width:min(280px,calc(100% - 16px));max-height:195px;overflow:auto;padding:14px 16px;background:#fffef9;border:1px solid #afc4b7;border-left:4px solid #34745d;border-radius:6px;box-shadow:0 6px 22px #203e322a;overflow-wrap:anywhere}
.node-card h3{margin:0 32px 8px 0;font-size:17px}.node-card p{margin:0;font-size:14px}
.node-card dl{margin:0;padding:0;border:0;grid-template-columns:max-content 1fr;font-size:13px;gap:4px 10px}.node-card dd{margin:0}
.close-card{position:absolute;top:6px;right:6px;padding:0 8px;border:0;font-size:21px;background:transparent}
svg{display:block;width:100%;touch-action:none;cursor:grab;user-select:none}
svg:active,.vertex:active{cursor:grabbing}
.tools{position:absolute;z-index:1;right:10px;top:10px;display:flex;align-items:center;background:#fff;border:1px solid #c9d4c7;border-radius:5px;font-size:13px}
.tools button{border:0;background:transparent}.tools output{min-width:38px;text-align:center}
.wire line{stroke:#81988e;stroke-width:1.6}.wire text,.value{paint-order:stroke;stroke:#f4f7f1;stroke-width:5;stroke-linejoin:round}
text{text-anchor:middle;font-family:inherit;pointer-events:none}.wire text{fill:#4f6459;font-size:12px}
.vertex{--node:#34745d;cursor:grab}.vertex.concept{--node:#526d98}.vertex.action{--node:#996229}
.core{fill:var(--node)}.halo{fill:none;stroke:var(--node);stroke-width:1.7;opacity:0}
.vertex[aria-pressed=true] .halo,.vertex:focus-visible .halo,.vertex:hover .halo{opacity:.85}
.vertex.changed .halo{stroke:#bf8126;stroke-width:3;opacity:1}.legend b{color:#836020}
.type{fill:white;font-size:12px;font-weight:600}.value{font-size:15px;fill:#213e32;font-weight:650}
.legend,.inspector{display:flex;gap:16px;align-items:center;flex-wrap:wrap;padding:10px 14px;font-size:13px}
.legend{background:#ffffffa8}.legend span::before{content:"";display:inline-block;width:9px;height:9px;background:#34745d;border-radius:50%;margin-right:5px}
.legend span:nth-child(2)::before{background:#526d98}.legend span:nth-child(3)::before{background:#996229}
.inspector{border-bottom:1px solid #ced8ca;margin-bottom:16px}
@media(max-width:650px){.network svg{height:350px}.tools{top:4px;right:4px}}
</style>
