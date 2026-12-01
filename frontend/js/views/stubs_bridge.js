import { api } from "../api.js";
const { ref, onMounted, defineComponent } = Vue;
export function createStubsBridge() {
  return defineComponent({
    name: "StubsBridge",
    setup() {
      const thermo = ref({});
      const humidity = ref({});
      async function load() {
        thermo.value = await api("/api/stubs/thermo");
        humidity.value = await api("/api/stubs/humidity");
      }
      async function setThermo(on) {
        await api("/api/stubs/thermo", { method: "POST", body: { connected: on, last_temp_c: on ? 860 : null } });
        await load();
      }
      async function setHumidity(on) {
        await api("/api/stubs/humidity", { method: "POST", body: { connected: on, rh_pct: on ? 42 : null } });
        await load();
      }
      onMounted(load);
      return { thermo, humidity, setThermo, setHumidity };
    },
    template: `
    <div class="panel">
      <h3>空桩桥</h3>
      <p class="muted">具名空桩：外置测温仪空桩、窑内湿度空桩。未接通不得用缓存顶替起烧或采温。</p>
      <div class="grid">
        <div class="panel">
          <h4>测温仪空桩</h4>
          <p>接通：<span :class="thermo.connected ? 'tag-ok' : 'tag-bad'">{{ thermo.connected ? '是' : '否' }}</span></p>
          <p>读数：{{ thermo.last_temp_c ?? '—' }}</p>
          <button class="primary" @click="setThermo(true)">接通</button>
          <button class="ghost" @click="setThermo(false)">断开</button>
        </div>
        <div class="panel">
          <h4>湿度空桩</h4>
          <p>接通：<span :class="humidity.connected ? 'tag-ok' : 'tag-bad'">{{ humidity.connected ? '是' : '否' }}</span></p>
          <p>湿度：{{ humidity.rh_pct ?? '—' }}%</p>
          <button class="primary" @click="setHumidity(true)">接通</button>
          <button class="ghost" @click="setHumidity(false)">断开</button>
        </div>
      </div>
    </div>`,
  });
}
