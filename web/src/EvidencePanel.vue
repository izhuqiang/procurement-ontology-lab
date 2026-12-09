<script setup lang="ts">
import { reasons, type Evidence } from "./api";
defineProps<{ line: Evidence }>();
</script>
<template>
  <div class="eyebrow">订单行证据 · {{ line.version }}</div>
  <h2>
    {{ line.order_no }} <small>/ {{ line.line_no }}</small>
  </h2>
  <p>{{ line.supplier_name }} · {{ line.material_code }}</p>
  <strong class="badge">{{ reasons[line.reason] }}</strong>
  <dl>
    <dt>订购量</dt>
    <dd>{{ line.ordered_qty }} {{ line.unit }}</dd>
    <dt>累计收货</dt>
    <dd>{{ line.posted_qty }} {{ line.unit }}</dd>
    <dt>未收量</dt>
    <dd>{{ line.outstanding_qty }} {{ line.unit }}</dd>
  </dl>
  <h3>已过账收货</h3>
  <p v-if="!line.receipts.length">截至 {{ line.as_of }} 尚无收货。</p>
  <div
    v-for="r in line.receipts"
    :key="r.receipt_no + '/' + r.line_no"
    class="ledger"
  >
    <b>{{ r.receipt_no }} / {{ r.line_no }}</b
    ><span>{{ r.posted_on }}</span
    ><strong>+{{ r.qty }} {{ r.unit }}</strong>
  </div>
  <dl>
    <dt>承诺日</dt>
    <dd>{{ line.promised_date }}</dd>
    <template v-if="'first_fulfilled_on' in line">
      <dt>首次收齐日</dt><dd>{{line.first_fulfilled_on ?? '截至统计日未收齐'}}</dd>
      <dt v-if="line.first_fulfilled_on">交付表现</dt>
      <dd v-if="line.first_fulfilled_on">{{line.fulfilled_on_time ? '按承诺日交齐' : '迟交 '+line.delivery_delay_days+' 天'}}</dd>
    </template>
    <dt>宽限期</dt>
    <dd>{{ line.grace_days }} 个自然日</dd>
    <dt>催交截止日</dt>
    <dd>{{ line.deadline }}</dd>
    <dt>统计日</dt>
    <dd>{{ line.as_of }}</dd>
    <template v-if="line.order_cancelled_on || line.line_cancelled_on"
      ><dt>取消日期</dt>
      <dd>{{ line.order_cancelled_on || line.line_cancelled_on }}</dd></template
    >
  </dl>
</template>
