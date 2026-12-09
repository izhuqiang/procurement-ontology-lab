<script setup lang="ts">
import { ref, onMounted, onUnmounted } from "vue";
import {
  api,
  query,
  ApiError,
  reasons,
  type Session,
  type Env,
  type Evidence,
  type Line,
  type List,
  type Diff,
  type Preview,
  type Draft,
} from "./api";
import EvidencePanel from "./EvidencePanel.vue";
import OntologyGraph from "./OntologyGraph.vue";
import CaseGallery from "./CaseGallery.vue";

const user = ref<Session>(),
  env = ref<Env>(),
  code = ref(""),
  msg = ref(""),
  notice = ref(""),
  busy = ref(false);
const graphTab = () => location.hash === "#cases" ? "履约案例库" : location.hash === "#ontology" ? "本体知识图谱" : "";
const graphTarget = ref<{order:string;line:number}>();
const overdueOrder = ref("desc");
function showGraph(r:Line) {
  graphTarget.value={order:r.order_no,line:r.line_no};
  day.value=r.as_of;
  version.value=r.version;
  selectTab("本体知识图谱");
}
const tab = ref(graphTab() || "待催交清单"),
  day = ref(""),
  version = ref(""),
  other = ref(""),
  supplier = ref(""),
  order = ref(""),
  page = ref(1);
const list = ref<List>(),
  diff = ref<Diff>(),
  line = ref<Evidence>(),
  preview = ref<Preview>(),
  draft = ref<Draft>();
const text = ref(""),
  requestKey = ref(""),
  existing = ref(""),
  oldEvidence = ref<Evidence>(),
  saving = ref(false);
let generation = 0,
  operation = 0;
const tabs = ["待催交清单", "订单检索", "版本对比", "本体知识图谱", "履约案例库"];
function close() {
  operation++;
  line.value = undefined;
  preview.value = undefined;
  draft.value = undefined;
  oldEvidence.value = undefined;
  existing.value = "";
  notice.value = "";
  text.value = "";
  requestKey.value = "";
}
function expired() {
  graphTarget.value=undefined;
  generation++;
  close();
  user.value = undefined;
  env.value = undefined;
  list.value = undefined;
  diff.value = undefined;
  supplier.value = "";
  order.value = "";
  sessionStorage.removeItem("csrf");
}
async function load(reset = true) {
  const i = ++generation;
  if (reset) page.value = 1;
  close();
  msg.value = "";
  list.value = undefined;
  diff.value = undefined;
  if (!env.value || ["本体知识图谱","履约案例库"].includes(tab.value)) return;
  const base = { dataset_id: env.value.dataset_id, as_of: day.value };
  try {
    if (tab.value === "版本对比") {
      const d = await api<Diff>(
        "/comparisons" +
          query({
            ...base,
            from_version: version.value,
            to_version: other.value,
          }),
      );
      if (i === generation) diff.value = d;
    } else {
      if (tab.value === "订单检索" && !order.value.trim()) return;
      const filter: Record<string, string> = {};
      if (tab.value === "订单检索") filter.order_no = order.value.trim();
      else {
        filter.overdue_order = overdueOrder.value;
        if (supplier.value.trim()) filter.supplier_code = supplier.value.trim();
      }
      const d = await api<List>(
        (tab.value === "订单检索" ? "/order-lines" : "/candidates") +
          query({
            ...base,
            ...filter,
            version: version.value,
            page: page.value,
            page_size: 10,
          }),
      );
      if (i === generation) list.value = d;
    }
  } catch (e) {
    if (i === generation) msg.value = (e as Error).message;
  }
}
async function start() {
  if (user.value?.csrf) sessionStorage.setItem("csrf", user.value.csrf);
  env.value = await api<Env>("/context");
  day.value = env.value.business_date;
  version.value = env.value.version;
  other.value =
    env.value.versions.find((v) => v !== version.value) || version.value;
  await load();
  if (location.pathname === "/followups/prepare") {
    const q = new URLSearchParams(location.search);
    await prepare(q.get("order_no") || "", Number(q.get("line_no")), q);
  }
}
async function login() {
  busy.value = true;
  try {
    user.value = await api<Session>("/session", "POST", {
      code: code.value.trim(),
    });
    sessionStorage.setItem("csrf", user.value.csrf!);
    code.value = "";
    await start();
  } catch (e) {
    msg.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function logout() {
  try {
    await api("/session", "DELETE");
    expired();
    msg.value = "";
  } catch (e) {
    msg.value = (e as Error).message;
  }
}
function navigateGraph() {
  if (graphTab() && tab.value !== graphTab()) {
    tab.value = graphTab();
    load();
  }
}
function selectTab(name: string) {
  tab.value = name;
  const url = new URL(location.href);
  url.hash = name === "履约案例库" ? "cases" : name === "本体知识图谱" ? "ontology" : "";
  history.replaceState(history.state, "", url);
  load();
}
onMounted(async () => {
  window.addEventListener("hashchange", navigateGraph);
  window.addEventListener("session-expired", expired);
  try {
    user.value = await api<Session>("/session");
    await start();
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 401))
      msg.value = (e as Error).message;
  }
});
onUnmounted(() => {
  window.removeEventListener("hashchange", navigateGraph);
  window.removeEventListener("session-expired", expired);
});
async function inspect(r: Line) {
  close();
  const id = operation;
  try {
    const ev = await api<Evidence>(
      "/orders/" +
        encodeURIComponent(r.order_no) +
        "/lines/" +
        r.line_no +
        "/explanation" +
        query({ dataset_id: r.dataset_id, as_of: r.as_of, version: r.version }),
    );
    if (id === operation) line.value = ev;
  } catch (e) {
    msg.value = (e as Error).message;
  }
}
async function prepare(
  order_no: string,
  line_no: number,
  link?: URLSearchParams,
  preserve = false,
) {
  const priorText = text.value,
    prior = line.value;
  close();
  const id = operation;
  try {
    const current = await api<Env>("/context");
    if (id !== operation) return;
    env.value = current;
    if (link && link.get("dataset_id") !== current.dataset_id) {
      msg.value = "数据集已切换，请从当前工作台重新选择订单行。";
      return;
    }
    const p = await api<Preview>("/draft-previews", "POST", {
      dataset_id: current.dataset_id,
      as_of: current.business_date,
      version: current.version,
      order_no,
      line_no,
    });
    if (id !== operation) return;
    preview.value = p;
    line.value = p.evidence;
    text.value = preserve ? priorText : p.body;
    if (
      preserve ||
      (link &&
        ["version", "as_of", "activation_seq", "context_rev"].some(
          (k) =>
            link.get(k) !==
            new URLSearchParams(p.confirm_url.split("?")[1]).get(k),
        ))
    )
      notice.value = "业务上下文已更新，请核对最新证据后确认。";
  } catch (e) {
    if (id !== operation) return;
    if (e instanceof ApiError && e.detail.evidence)
      line.value = e.detail.evidence;
    notice.value = (e as Error).message;
    if (!line.value) msg.value = notice.value;
    if (preserve) text.value = priorText;
  }
  if (preserve && id === operation) oldEvidence.value = prior;
}
async function save() {
  const p = preview.value,
    r = line.value;
  if (!p || !r || saving.value) return;
  const id = operation;
  saving.value = true;
  try {
    requestKey.value ||= crypto.randomUUID();
    const saved = await api<Draft>(
      "/drafts",
      "POST",
      {
        dataset_id: r.dataset_id,
        as_of: r.as_of,
        expected_version: r.version,
        expected_activation_seq: p.activation_seq,
        expected_context_rev: p.context_rev,
        order_no: r.order_no,
        line_no: r.line_no,
        body: text.value,
      },
      requestKey.value,
    );
    if (id === operation) {
      draft.value = saved;
      preview.value = undefined;
      notice.value = "草稿已保存";
    }
  } catch (e) {
    if (id !== operation) return;
    if (
      e instanceof ApiError &&
      ["VERSION_CHANGED", "CONTEXT_CHANGED"].includes(e.detail.code)
    ) {
      if (
        e.detail.code === "CONTEXT_CHANGED" &&
        (await api<Env>("/context")).dataset_id !== r.dataset_id
      ) {
        preview.value = undefined;
        notice.value = "数据集已切换，请从当前工作台重新选择订单行。";
        return;
      }
      await prepare(r.order_no, r.line_no, undefined, true);
    } else {
      notice.value = (e as Error).message;
      if (e instanceof ApiError) existing.value = e.detail.draft_id || "";
    }
  } finally {
    saving.value = false;
  }
}
async function openExisting() {
  try {
    draft.value = await api<Draft>("/drafts/" + existing.value);
    line.value = draft.value.evidence;
    preview.value = undefined;
    existing.value = "";
    notice.value = "已保存草稿";
  } catch (e) {
    notice.value = (e as Error).message;
  }
}
async function changeAdmin(mode: string) {
  if (!env.value) return;
  try {
    env.value =
      mode === "规则"
        ? await api<Env>("/active-version", "PUT", {
            version: version.value,
            expected_activation_seq: env.value.activation_seq,
          })
        : await api<Env>("/context", "PUT", {
            dataset_id: env.value.dataset_id,
            business_date: day.value,
            expected_context_rev: env.value.context_rev,
          });
    await load();
    msg.value = "当前环境已更新";
  } catch (e) {
    msg.value = (e as Error).message;
    env.value = await api<Env>("/context");
  }
}
</script>
<template>
  <header>
    <div class="brand"><i aria-hidden="true">▤</i> 履约工作台</div>
    <span v-if="user"
      >{{ user.subject }}
      <button class="plain" @click="logout">退出</button></span
    >
  </header>
  <main v-if="!user" class="auth">
    <section class="auth-title">
      <div class="eyebrow">采购运营 / 工作台</div>
      <h1>采购履约<br />工作台<span>。</span></h1>
      <p>查看待催交订单，核对收货依据，确认跟进草稿。</p>
    </section>
    <form class="login" @submit.prevent="login">
      <h2>登录工作台</h2>
      <label
        >一次性登录码<input
          v-model="code"
          required
          autocomplete="one-time-code"
          placeholder="输入 CLI 签发的登录码" /></label
      ><button class="primary" :disabled="busy">进入工作台 →</button>
      <p role="alert" v-if="msg">{{ msg }}</p>
    </form>
  </main>
  <main v-else-if="env">
    <div class="eyebrow">采购运营 / {{ tab === "履约案例库" ? "cases-01" : env.dataset_id }}</div>
    <h1>采购履约</h1>
    <nav>
      <button
        v-for="t in tabs"
        :class="{ active: tab === t }"
        @click="selectTab(t)"
      >
        {{ t }}
      </button>
    </nav>
    <div class="filters">
      <label
        >统计日期<input
          type="date"
          v-model="day"
          :min="tab === '履约案例库' ? '2026-12-08' : env.min_as_of"
          :max="tab === '履约案例库' ? '2026-12-09' : env.max_as_of"
          @change="load()"
      /></label>
      <label
        >{{ tab === "版本对比" ? "原规则" : "规则版本"
        }}<select v-model="version" @change="load()">
          <option v-for="v in env.versions">{{ v }}</option>
        </select></label
      >
      <label v-if="tab === '版本对比'"
        >对比规则<select v-model="other" @change="load()">
          <option v-for="v in env.versions">{{ v }}</option>
        </select></label
      >
      <form v-else-if="!['本体知识图谱','履约案例库'].includes(tab)" @submit.prevent="load()">
        <label v-if="tab === '订单检索'"
          >订单号<input v-model="order" placeholder="例如 PO-101" /></label
        ><label v-else
          >供应商编码<input
            v-model="supplier"
            placeholder="全部供应商"
            list="supplier-options"
        /></label>
        <datalist id="supplier-options">
          <option v-for="g in list?.supplier_groups" :value="g.supplier_code">
            {{ g.name }}
          </option></datalist
        ><button>查询</button>
      </form>
    </div>
    <div v-if="user.role === 'admin' && tab !== '履约案例库'" class="admin">
      当前环境 {{ env.business_date }} · {{ env.version }}
      <button @click="changeAdmin('规则')">激活所选版本</button
      ><button @click="changeAdmin('日期')">设置业务日</button>
    </div>
    <p v-if="msg" role="alert">{{ msg }}</p>
    <CaseGallery v-if="tab === '履约案例库'" :day="day" :version="version" @inspect="inspect" @day-change="value=>{day=value;load()}" />
    <OntologyGraph v-if="tab === '本体知识图谱'" :key="env.dataset_id"
      :dataset="env.dataset_id" :day="day" :version="version" :initial-target="graphTarget" @inspect="inspect" />
    <template v-if="list">
      <div class="metrics">
        <section>
          <label>{{ tab === "订单检索" ? "未收量" : "待催交量" }}</label
          ><strong v-for="(n, u) in list.totals_by_unit"
            >{{ n }}<small>{{ u }}</small></strong
          ><strong v-if="!list.total">0</strong>
        </section>
        <section>
          <label>订单行</label><strong>{{ list.total }}</strong>
        </section>
        <section>
          <label>供应商</label
          ><strong>{{ list.supplier_groups.length }}</strong>
        </section>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>订单 / 行</th>
              <th>供应商</th>
              <th>催交截止日</th>
              <th v-if="tab==='待催交清单'" :aria-sort="overdueOrder==='desc'?'descending':'ascending'"><button @click="overdueOrder=overdueOrder==='desc'?'asc':'desc';load()">催交逾期天数 {{overdueOrder==='desc'?'↓':'↑'}}</button></th>
              <th>最近收货日</th>
              <th>未收量</th>
              <th>判定依据</th>
              <th>关系图谱</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in list.items" :key="r.order_no + '/' + r.line_no">
              <td>
                <button class="link" @click="inspect(r)">
                  {{ r.order_no }} / {{ r.line_no }}
                </button>
              </td>
              <td>
                {{ r.supplier_name }} <small>{{ r.supplier_code }}</small>
              </td>
              <td>{{ r.deadline }}</td>
              <td v-if="tab==='待催交清单'">{{r.followup_overdue_days}} 天</td>
              <td>{{r.last_receipt_on ?? '尚无收货'}}</td>
              <td>{{ r.outstanding_qty }} {{ r.unit }}</td>
              <td>{{ reasons[r.reason] }}</td>
              <td><button class="link" @click="showGraph(r)">查看图谱</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!list.total">
        {{ tab === "订单检索" ? "没有匹配的订单行" : "当前范围无待催交订单行" }}
      </p>
      <footer>
        <button
          :disabled="page === 1"
          @click="
            page--;
            load(false);
          "
        >
          上一页
        </button>
        第 {{ page }} 页
        <button
          :disabled="page * 10 >= list.total"
          @click="
            page++;
            load(false);
          "
        >
          下一页
        </button>
      </footer>
    </template>
    <template v-if="diff"
      ><div class="metrics">
        <section>
          <label>移出清单</label><strong>{{ diff.removed.length }}</strong>
        </section>
        <section>
          <label>进入清单</label><strong>{{ diff.added.length }}</strong>
        </section>
        <section>
          <label>持续待催交</label
          ><strong>{{ diff.unchanged_eligible_count }}</strong>
        </section>
      </div>
      <article v-for="d in [...diff.removed, ...diff.added]" class="change">
        <h3>
          {{ d.after.order_no }} / {{ d.after.line_no }} ·
          {{ d.after.eligible ? "进入" : "移出" }}
        </h3>
        <p>共同事实 · 承诺 {{d.before.promised_date}}，订购 {{d.before.ordered_qty}}，已收 {{d.before.posted_qty}}，未收 {{d.before.outstanding_qty}} {{d.before.unit}}。</p>
        <div class="rule-pair"><section v-for="r in [d.before,d.after]" :key="r.version">
          <strong>{{r.version}} · 宽限 {{r.grace_days}} 天</strong>
          <span>截止 {{r.deadline}}</span><b>{{reasons[r.reason]}}</b>
          <button class="link" @click="inspect(r)">查看证据</button>
        </section></div>
      </article>
      <p v-if="!diff.removed.length && !diff.added.length">
        两个版本的候选清单一致。
      </p></template
    >
  </main>
  <p v-else role="alert">{{ msg || "正在读取业务上下文…" }}</p>
  <div v-if="line" class="scrim" @click.self="close">
    <aside role="dialog" aria-label="订单行证据">
      <button class="dismiss" @click="close" aria-label="关闭">×</button
      ><EvidencePanel :line="line" />
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="oldEvidence">
        原确认依据 · {{ oldEvidence.version }} ·
        {{ reasons[oldEvidence.reason] }} · 截止 {{ oldEvidence.deadline }}
      </p>
      <template v-if="draft"
        ><h3>已保存草稿</h3>
        <p class="body">{{ draft.body }}</p>
        <small>{{ draft.id }} · {{ draft.created_at }} UTC</small></template
      >
      <template v-else-if="preview || oldEvidence"
        ><label
          >草稿正文<textarea
            v-model="text"
            maxlength="2000"
            rows="4"
            :readonly="!preview"
            @input="requestKey = ''"
          ></textarea></label
        ><button
          class="primary"
          :disabled="!preview || !!existing || !text.trim() || saving"
          @click="save"
        >
          保存草稿
        </button></template
      >
      <button
        v-else-if="
          line.eligible &&
          line.dataset_id === env?.dataset_id &&
          user?.role === 'buyer' &&
          line.version === env?.version &&
          line.as_of === env?.business_date
        "
        class="primary"
        @click="prepare(line.order_no, line.line_no)"
      >
        准备催交草稿
      </button>
      <button v-if="existing" @click="openExisting">打开原草稿</button>
    </aside>
  </div>
</template>
