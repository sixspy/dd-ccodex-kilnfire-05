import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;
export function createInspectDesk() {
  return defineComponent({
    name: "InspectDesk",
    setup() {
      const items = ref([]);
      const shadow = ref([]);
      const form = ref({ firing_id: 1, grade: "优等", qty: 10, note: "", mode: "formal", lock_key: "inspect-write" });
      const msg = ref("");
      async function load() {
        const res = await api("/api/inspect");
        items.value = res.items || [];
        shadow.value = res.shadow || [];
      }
      async function submit() {
        msg.value = "";
        try {
          if (form.value.mode === "formal") {
            await api("/api/locks/acquire", { method: "POST", body: { lock_key: "inspect-write", ttl_seconds: 180 } });
          }
          await api("/api/inspect", { method: "POST", body: form.value });
          await load();
        } catch (e) { msg.value = e.message; }
      }
      onMounted(load);
      return { items, shadow, form, msg, submit, load };
    },
    template: `
    <div class="panel">
      <h3>出窑检选</h3>
      <p class="muted">正式检选必须对齐已封存窑次，并把检选版本钉到封存代次（aligned_seal_id）；未对齐代次的批次在货位仓页红色禁入。影子模式写入旁路表。</p>
      <div class="row">
        <div><label>窑次ID</label><input type="number" v-model.number="form.firing_id" /></div>
        <div><label>等级</label><select v-model="form.grade"><option>优等</option><option>合格</option><option>次品</option><option>废品</option></select></div>
        <div><label>数量</label><input type="number" v-model.number="form.qty" /></div>
        <div><label>模式</label><select v-model="form.mode"><option value="formal">正式</option><option value="shadow">影子</option></select></div>
        <div><label>&nbsp;</label><button class="primary" @click="submit">登记检选</button></div>
      </div>
      <p class="tag-bad" v-if="msg">{{ msg }}</p>
    </div>
    <div class="panel">
      <table>
        <thead><tr><th>ID</th><th>窑次</th><th>等级</th><th>数量</th><th>对齐封存</th><th>封存代次 aligned_seal_id</th><th>封存戳</th><th>操作者</th></tr></thead>
        <tbody>
          <tr v-for="it in items" :key="it.id">
            <td>{{ it.id }}</td><td>{{ it.run_no }}</td><td>{{ it.grade }}</td><td>{{ it.qty }}</td>
            <td :class="it.aligned_seal ? 'tag-ok' : 'tag-bad'">{{ it.aligned_seal ? '是' : '否' }}</td>
            <td :class="it.aligned_seal_id ? 'tag-ok' : 'tag-bad'">
              {{ it.aligned_seal_id ? '代次#' + it.aligned_seal_id : '未挂代次' }}
            </td>
            <td class="muted">{{ it.seal_token ? String(it.seal_token).slice(0, 12) : '—' }}</td>
            <td>{{ it.operator }}</td>
          </tr>
        </tbody>
      </table>
    </div>`,
  });
}
