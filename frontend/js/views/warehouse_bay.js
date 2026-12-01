import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;
export function createWarehouseBay() {
  return defineComponent({
    name: "WarehouseBay",
    setup() {
      const bays = ref([]);
      const puts = ref([]);
      const bayForm = ref({ bay_code: "", capacity: 200 });
      const putForm = ref({ inspect_lot_id: 1, bay_code: "W-A1", qty: 5 });
      const msg = ref("");
      async function load() {
        const res = await api("/api/warehouse");
        bays.value = res.bays || [];
        puts.value = res.puts || [];
      }
      async function createBay() { await api("/api/warehouse/bays", { method: "POST", body: bayForm.value }); await load(); }
      async function put() {
        try { await api("/api/warehouse/puts", { method: "POST", body: putForm.value }); await load(); }
        catch (e) { msg.value = e.message; }
      }
      onMounted(load);
      return { bays, puts, bayForm, putForm, msg, createBay, put };
    },
    template: `
    <div class="panel">
      <h3>货位仓</h3>
      <div class="row">
        <div><label>货位码</label><input v-model="bayForm.bay_code" /></div>
        <div><label>容量</label><input type="number" v-model.number="bayForm.capacity" /></div>
        <div><label>&nbsp;</label><button class="primary" @click="createBay">新货位</button></div>
      </div>
      <div class="row" style="margin-top:10px">
        <div><label>检选批次ID</label><input type="number" v-model.number="putForm.inspect_lot_id" /></div>
        <div><label>货位</label><input v-model="putForm.bay_code" /></div>
        <div><label>数量</label><input type="number" v-model.number="putForm.qty" /></div>
        <div><label>&nbsp;</label><button class="ghost" @click="put">入仓</button></div>
      </div>
      <p class="tag-bad" v-if="msg">{{ msg }}</p>
    </div>
    <div class="grid">
      <div class="panel" v-for="b in bays" :key="b.id">
        <strong>{{ b.bay_code }}</strong>
        <p class="muted">已用 {{ b.used }} / {{ b.capacity }}</p>
      </div>
    </div>`,
  });
}
