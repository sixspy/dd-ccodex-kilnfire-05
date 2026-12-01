import { createFiringBoard } from "./views/firing_board.js";
import { createCurveSeal } from "./views/curve_seal.js";
import { createInspectDesk } from "./views/inspect_desk.js";
import { createGlazeBatch } from "./views/glaze_batch.js";
import { createCartLoad } from "./views/cart_load.js";
import { createWarehouseBay } from "./views/warehouse_bay.js";
import { createStubsBridge } from "./views/stubs_bridge.js";
import { createAuditLog } from "./views/audit_log.js";
import { createHandbook } from "./views/handbook.js";
import { createLoadingDesk } from "./views/loading_desk.js";
import { api, setToken, getToken } from "./api.js";

const { createApp, ref, computed, onMounted } = Vue;

const tabs = [
  { id: "firing", label: "窑次看板" },
  { id: "curve", label: "测温曲线" },
  { id: "inspect", label: "出窑检选" },
  { id: "glaze", label: "釉料批次" },
  { id: "cart", label: "窑车装窑" },
  { id: "warehouse", label: "货位仓" },
  { id: "stubs", label: "空桩桥" },
  { id: "loading", label: "装窑明细" },
  { id: "handbook", label: "窑场手册" },
  { id: "audit", label: "操作审计" },
];

createApp({
  setup() {
    const user = ref(null);
    const tab = ref("firing");
    const username = ref("chief");
    const password = ref("kiln-demo");
    const err = ref("");

    async function doLogin() {
      err.value = "";
      try {
        const res = await api("/api/login", { method: "POST", body: { username: username.value, password: password.value } });
        setToken(res.token);
        user.value = res;
      } catch (e) {
        err.value = String(e.message || e);
      }
    }

    function logout() {
      setToken("");
      user.value = null;
    }

    onMounted(async () => {
      if (!getToken()) return;
      try {
        user.value = await api("/api/me");
      } catch {
        setToken("");
      }
    });

    const view = computed(() => {
      switch (tab.value) {
        case "firing": return createFiringBoard();
        case "curve": return createCurveSeal();
        case "inspect": return createInspectDesk();
        case "glaze": return createGlazeBatch();
        case "cart": return createCartLoad();
        case "warehouse": return createWarehouseBay();
        case "stubs": return createStubsBridge();
        case "loading": return createLoadingDesk();
        case "handbook": return createHandbook();
        case "audit": return createAuditLog();
        default: return createFiringBoard();
      }
    });

    return { user, tab, tabs, username, password, err, doLogin, logout, view };
  },
  template: `
  <header>
    <h1><span class="brand">kilnfire</span>陶瓷窑炉烧成台账</h1>
    <div v-if="user" class="muted">{{ user.display_name || user.username }} · {{ user.role }}
      <button class="ghost" style="margin-left:8px" @click="logout">退出</button>
    </div>
  </header>
  <div v-if="!user" class="login-wrap panel">
    <h2>登录</h2>
    <p class="muted">默认 chief / kiln-demo（窑长）</p>
    <label>用户</label>
    <input v-model="username" />
    <label style="margin-top:8px">口令</label>
    <input type="password" v-model="password" />
    <p class="tag-bad" v-if="err">{{ err }}</p>
    <button class="primary" style="margin-top:12px;width:100%" @click="doLogin">进入窑场</button>
  </div>
  <template v-else>
    <nav>
      <button v-for="t in tabs" :key="t.id" :class="{active: tab===t.id}" @click="tab=t.id">{{ t.label }}</button>
    </nav>
    <main>
      <component :is="view" />
    </main>
  </template>
  `,
}).mount("#app");
