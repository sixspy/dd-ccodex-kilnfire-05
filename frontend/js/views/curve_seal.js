import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;

export function createCurveSeal() {
  return defineComponent({
    name: "CurveSeal",
    setup() {
      const firingId = ref(2);
      const data = ref({ points: [], seal: null, shadow_edits: [] });
      const point = ref({ minute_offset: 0, temp_c: 25, use_stub: false });
      const msg = ref("");
      async function load() {
        data.value = await api(`/api/curves/${firingId.value}`);
      }
      async function addPoint() {
        try {
          await api(`/api/curves/${firingId.value}/points`, { method: "POST", body: point.value });
          await load();
        } catch (e) { msg.value = e.message; }
      }
      async function acquire() {
        await api("/api/locks/acquire", { method: "POST", body: { lock_key: "curve-seal", ttl_seconds: 180 } });
      }
      async function seal() {
        try {
          await acquire();
          await api(`/api/curves/${firingId.value}/seal`, { method: "POST", body: { lock_key: "curve-seal" } });
          await load();
        } catch (e) { msg.value = e.message; }
      }
      async function shadow() {
        try {
          await api(`/api/curves/${firingId.value}/shadow-edit`, { method: "POST", body: { minute_offset: point.value.minute_offset, temp_c: point.value.temp_c } });
          await load();
        } catch (e) { msg.value = e.message; }
      }
      onMounted(load);
      return { firingId, data, point, msg, load, addPoint, seal, shadow };
    },
    template: `
    <div class="panel">
      <h3>测温曲线封存</h3>
      <div class="row">
        <div><label>窑次ID</label><input type="number" v-model.number="firingId" @change="load" /></div>
        <div><label>分钟</label><input type="number" v-model.number="point.minute_offset" /></div>
        <div><label>温度</label><input type="number" v-model.number="point.temp_c" /></div>
        <div><label>用测温桩</label><select v-model="point.use_stub"><option :value="false">否</option><option :value="true">是</option></select></div>
        <div><label>&nbsp;</label><button class="primary" @click="addPoint">写入测温点</button></div>
        <div><label>&nbsp;</label><button class="ghost" @click="seal">封存曲线</button></div>
        <div><label>&nbsp;</label><button class="ghost" @click="shadow">影子改点</button></div>
      </div>
      <p class="tag-bad" v-if="msg">{{ msg }}</p>
      <p class="muted" v-if="data.seal">封存戳 {{ data.seal.seal_token }} · 峰温 {{ data.seal.peak_c }}</p>
    </div>
    <div class="panel">
      <table>
        <thead><tr><th>分钟</th><th>温度</th><th>来源</th></tr></thead>
        <tbody><tr v-for="p in data.points" :key="p.id"><td>{{ p.minute_offset }}</td><td>{{ p.temp_c }}</td><td>{{ p.source }}</td></tr></tbody>
      </table>
    </div>`,
  });
}
