import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;
export function createCartLoad() {
  return defineComponent({
    name: "CartLoad",
    setup() {
      const items = ref([]);
      const form = ref({ code: "", shelf_tiers: 6 });
      async function load() { items.value = (await api("/api/carts")).items || []; }
      async function create() { await api("/api/carts", { method: "POST", body: form.value }); await load(); }
      async function occupy(id) { await api(`/api/carts/${id}/occupy`, { method: "POST", body: {} }); await load(); }
      async function release(id) { await api(`/api/carts/${id}/release`, { method: "POST", body: {} }); await load(); }
      onMounted(load);
      return { items, form, create, occupy, release };
    },
    template: `
    <div class="panel">
      <h3>窑车装窑</h3>
      <div class="row">
        <div><label>车号</label><input v-model="form.code" /></div>
        <div><label>层数</label><input type="number" v-model.number="form.shelf_tiers" /></div>
        <div><label>&nbsp;</label><button class="primary" @click="create">登记窑车</button></div>
      </div>
    </div>
    <div class="panel">
      <table>
        <thead><tr><th>ID</th><th>车号</th><th>层数</th><th>状态</th><th></th></tr></thead>
        <tbody>
          <tr v-for="it in items" :key="it.id">
            <td>{{ it.id }}</td><td>{{ it.code }}</td><td>{{ it.shelf_tiers }}</td><td>{{ it.status }}</td>
            <td>
              <button class="ghost" @click="occupy(it.id)">装窑占用</button>
              <button class="ghost" @click="release(it.id)">释放</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>`,
  });
}
