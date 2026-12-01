import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;
export function createHandbook() {
  return defineComponent({
    name: "Handbook",
    setup() {
      const items = ref([]);
      const detail = ref(null);
      async function load() {
        items.value = (await api("/api/handbook")).items || [];
      }
      async function open(id) {
        detail.value = await api(`/api/handbook/${id}`);
      }
      onMounted(load);
      return { items, detail, open };
    },
    template: `
    <div class="panel">
      <h3>窑场手册</h3>
      <div class="row">
        <button class="ghost" v-for="it in items" :key="it.id" @click="open(it.id)">{{ it.title }}</button>
      </div>
      <div v-if="detail" style="margin-top:12px">
        <h4>{{ detail.title }}</h4>
        <ul>
          <li v-for="(b,i) in detail.bullets" :key="i">{{ b }}</li>
        </ul>
      </div>
    </div>`,
  });
}
