import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;

export function createFiringBoard() {
  return defineComponent({
    name: "FiringBoard",
    setup() {
      const items = ref([]);
      const form = ref({ kiln_id: 1, cart_id: 1, glaze_batch_id: 1, run_no: "", target_peak_c: 1260, note: "" });
      const msg = ref("");
      async function load() {
        const res = await api("/api/firings");
        items.value = res.items || [];
      }
      async function create() {
        msg.value = "";
        try {
          await api("/api/firings", { method: "POST", body: form.value });
          await load();
        } catch (e) { msg.value = e.message; }
      }
      async function start(id) {
        try { await api(`/api/firings/${id}/start`, { method: "POST", body: {} }); await load(); }
        catch (e) { msg.value = e.message; }
      }
      async function finish(id) {
        try { await api(`/api/firings/${id}/finish`, { method: "POST", body: {} }); await load(); }
        catch (e) { msg.value = e.message; }
      }
      onMounted(load);
      return { items, form, msg, create, start, finish, load };
    },
    template: `
    <div class="panel">
      <h3>窑次看板</h3>
      <p class="muted">起烧前须接通测温仪空桩与湿度空桩；结束前须完成曲线封存。</p>
      <div class="row">
        <div><label>窑炉ID</label><input type="number" v-model.number="form.kiln_id" /></div>
        <div><label>窑车ID</label><input type="number" v-model.number="form.cart_id" /></div>
        <div><label>釉料ID</label><input type="number" v-model.number="form.glaze_batch_id" /></div>
        <div><label>窑次号</label><input v-model="form.run_no" placeholder="F-日期-序号" /></div>
        <div><label>目标峰温</label><input type="number" v-model.number="form.target_peak_c" /></div>
        <div><label>&nbsp;</label><button class="primary" @click="create">开立窑次</button></div>
      </div>
      <p class="tag-bad" v-if="msg">{{ msg }}</p>
    </div>
    <div class="panel">
      <table>
        <thead><tr><th>ID</th><th>窑次号</th><th>窑/车</th><th>状态</th><th>封存</th><th>峰温目标</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="it in items" :key="it.id">
            <td>{{ it.id }}</td><td>{{ it.run_no }}</td>
            <td>{{ it.kiln_code }} / {{ it.cart_code }}</td>
            <td>{{ it.state }}</td>
            <td :class="it.sealed ? 'tag-ok' : 'tag-bad'">{{ it.sealed ? '已封' : '未封' }}</td>
            <td>{{ it.target_peak_c }}</td>
            <td>
              <button class="ghost" @click="start(it.id)">起烧</button>
              <button class="ghost" @click="finish(it.id)">结束</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>`,
  });
}
