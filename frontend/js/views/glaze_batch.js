import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;
export function createGlazeBatch() {
  return defineComponent({
    name: "GlazeBatch",
    setup() {
      const items = ref([]);
      const form = ref({ batch_no: "", formula: "", note: "" });
      async function load() { items.value = (await api("/api/glazes")).items || []; }
      async function create() { await api("/api/glazes", { method: "POST", body: form.value }); await load(); }
      async function close(id) { await api(`/api/glazes/${id}/close`, { method: "POST", body: {} }); await load(); }
      onMounted(load);
      return { items, form, create, close };
    },
    template: `
    <div class="panel">
      <h3>釉料批次</h3>
      <div class="row">
        <div><label>批号</label><input v-model="form.batch_no" /></div>
        <div><label>配方</label><input v-model="form.formula" /></div>
        <div><label>备注</label><input v-model="form.note" /></div>
        <div><label>&nbsp;</label><button class="primary" @click="create">新建</button></div>
      </div>
    </div>
    <div class="panel">
      <table>
        <thead><tr><th>ID</th><th>批号</th><th>配方</th><th>状态</th><th></th></tr></thead>
        <tbody>
          <tr v-for="it in items" :key="it.id">
            <td>{{ it.id }}</td><td>{{ it.batch_no }}</td><td>{{ it.formula }}</td><td>{{ it.status }}</td>
            <td><button class="ghost" v-if="it.status==='open'" @click="close(it.id)">关闭</button></td>
          </tr>
        </tbody>
      </table>
    </div>`,
  });
}
