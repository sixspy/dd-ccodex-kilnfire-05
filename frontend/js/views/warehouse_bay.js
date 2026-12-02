import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;

// kilnfire-05：入仓写口固定占位互斥键（与后端 warehouse_svc.ENTRY_MUTEX_KEY 一致）
const ENTRY_MUTEX_KEY = "检选入仓互斥";

export function createWarehouseBay() {
  return defineComponent({
    name: "WarehouseBay",
    setup() {
      const bays = ref([]);
      const puts = ref([]);
      const lots = ref([]);
      const bayForm = ref({ bay_code: "", capacity: 200 });
      const putForm = ref({ inspect_lot_id: null, bay_code: "W-A1", qty: 5 });
      const msg = ref("");
      const busyLot = ref(null);

      async function load() {
        const res = await api("/api/warehouse");
        bays.value = res.bays || [];
        puts.value = res.puts || [];
        lots.value = res.lots || [];
        // 默认选中第一个可入仓批次；没有则留空，绝不在未对齐批次上假绿
        const firstEnterable = lots.value.find((l) => l.enterable);
        if (putForm.value.inspect_lot_id == null && firstEnterable) {
          putForm.value.inspect_lot_id = firstEnterable.id;
        }
      }
      async function createBay() {
        msg.value = "";
        try {
          await api("/api/warehouse/bays", { method: "POST", body: bayForm.value });
          await load();
        } catch (e) { msg.value = e.message; }
      }
      async function acquireMutex() {
        await api("/api/locks/acquire", {
          method: "POST",
          body: { lock_key: ENTRY_MUTEX_KEY, ttl_seconds: 180 },
        });
      }
      async function put(lot) {
        msg.value = "";
        const lotId = lot ? lot.id : putForm.value.inspect_lot_id;
        const target = lots.value.find((l) => l.id === Number(lotId));
        if (!target || !target.enterable) {
          msg.value = "检选版本与封存代次未对齐，货位零写入、禁止入仓";
          return;
        }
        busyLot.value = target.id;
        try {
          await acquireMutex();
          await api("/api/warehouse/puts", {
            method: "POST",
            body: {
              inspect_lot_id: target.id,
              bay_code: putForm.value.bay_code,
              qty: putForm.value.qty,
            },
          });
          await load();
        } catch (e) {
          msg.value = e.message;
        } finally {
          busyLot.value = null;
        }
      }
      onMounted(load);
      return { bays, puts, lots, bayForm, putForm, msg, busyLot, createBay, put, ENTRY_MUTEX_KEY };
    },
    template: `
    <div class="panel">
      <h3>货位仓 · 检选对齐入仓</h3>
      <p class="muted">入仓双外键核对：检选版本（批次ID）必须对齐封存代次（seal_id）；未对齐批次红色禁入，写口持「${ENTRY_MUTEX_KEY}」互斥。</p>
      <div class="row">
        <div><label>货位码</label><input v-model="bayForm.bay_code" /></div>
        <div><label>容量</label><input type="number" v-model.number="bayForm.capacity" /></div>
        <div><label>&nbsp;</label><button class="primary" @click="createBay">新货位</button></div>
      </div>
      <div class="row" style="margin-top:10px">
        <div>
          <label>检选批次（仅可入仓可选）</label>
          <select v-model.number="putForm.inspect_lot_id">
            <option :value="null" disabled>请选择检选批次</option>
            <option v-for="l in lots" :key="l.id" :value="l.id" :disabled="!l.enterable">
              #{{ l.id }} {{ l.run_no }} · {{ l.grade }} · {{ l.enterable ? '代次#' + (l.seal_id || l.aligned_seal_id) + ' 可入仓' : '未对齐·禁入仓' }}
            </option>
          </select>
        </div>
        <div><label>货位</label><input v-model="putForm.bay_code" /></div>
        <div><label>数量</label><input type="number" v-model.number="putForm.qty" /></div>
        <div><label>&nbsp;</label><button class="primary" :disabled="!putForm.inspect_lot_id" @click="put()">入仓</button></div>
      </div>
      <p class="tag-bad" v-if="msg">{{ msg }}</p>
    </div>
    <div class="panel">
      <h3>检选批次对齐投影（版本 ↔ 封存代次）</h3>
      <div class="table-wrap">
      <table>
        <thead><tr><th>批次ID</th><th>窑次</th><th>等级</th><th>数量</th><th>对齐标志</th><th>封存代次</th><th>核对 align_ok</th><th>入仓资格</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="l in lots" :key="l.id">
            <td>{{ l.id }}</td>
            <td>{{ l.run_no }}</td>
            <td>{{ l.grade }}</td>
            <td>{{ l.qty }}</td>
            <td :class="l.aligned_seal ? 'tag-ok' : 'tag-bad'">{{ l.aligned_seal ? '是' : '否' }}</td>
            <td>{{ l.aligned_seal_id ? '代次#' + l.aligned_seal_id + (l.seal_token ? '（' + String(l.seal_token).slice(0,8) + '）' : '') : '缺失' }}</td>
            <td :class="l.align_ok ? 'tag-ok' : 'tag-bad'">{{ l.align_ok ? '一致' : '错位/不齐' }}</td>
            <td :class="l.enterable ? 'tag-ok' : 'tag-bad'">{{ l.enterable ? '可入仓' : '未对齐·禁入仓' }}</td>
            <td>
              <button class="primary" :disabled="!l.enterable || busyLot === l.id" @click="put(l)">
                {{ busyLot === l.id ? '入仓中…' : '入仓' }}
              </button>
            </td>
          </tr>
          <tr v-if="!lots.length"><td colspan="9" class="muted">暂无检选批次</td></tr>
        </tbody>
      </table>
      </div>
    </div>
    <div class="grid">
      <div class="panel" v-for="b in bays" :key="b.id">
        <strong>{{ b.bay_code }}</strong>
        <p class="muted">已用 {{ b.used }} / {{ b.capacity }}</p>
      </div>
    </div>
    <div class="panel">
      <h3>正式入仓流水（双外键可追）</h3>
      <div class="table-wrap">
      <table>
        <thead><tr><th>入仓行ID</th><th>检选版本</th><th>封存代次 seal_id</th><th>窑次</th><th>货位</th><th>数量</th><th>时间</th></tr></thead>
        <tbody>
          <tr v-for="p in puts" :key="p.id">
            <td>{{ p.id }}</td>
            <td>#{{ p.inspect_lot_id }}<span v-if="p.lot_grade"> · {{ p.lot_grade }}</span></td>
            <td :class="p.seal_id ? 'tag-ok' : 'tag-bad'">{{ p.seal_id ? '#' + p.seal_id : '缺失（事故残留）' }}</td>
            <td>{{ p.run_no || '—' }}</td>
            <td>{{ p.bay_code }}</td>
            <td>{{ p.qty }}</td>
            <td class="muted">{{ p.created_at }}</td>
          </tr>
          <tr v-if="!puts.length"><td colspan="7" class="muted">暂无正式入仓行</td></tr>
        </tbody>
      </table>
      </div>
    </div>`,
  });
}
