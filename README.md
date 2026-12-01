# kilnfire · 陶瓷窑炉烧成台账

## 所属领域 / 子方向

- **所属领域**：其它垂类
- **子方向**：工艺窑业 · 陶瓷窑炉烧成与出窑检选（非电力现货、非种业田间、非矿石化验、非跨链桥）

## 产品一句话

窑车编组装窑 → 烧成窑次起停与测温曲线采集 → **曲线封存** → 出窑检选分级 → 釉料批次追溯 → 成品货位入仓。  
关键不变量：曲线封存后禁改测温点；出窑检选必须对齐已封存窑次；外置测温仪/窑内湿度为空桩，未接通不得用缓存顶替。

## 技术栈

- FastAPI + SQLite + Vue 3（CDN）全中文 UI
- 单服务 Docker：`docker compose up -d --build`
- 开发回路：`uvicorn app:app --reload --port 12640` + `pytest`

## 一键起

```bash
docker compose up -d --build
# 浏览器 http://localhost:12640
# 默认账密 chief / kiln-demo（显示名：窑长）
```

## 模块

后端：`kiln_svc` / `firing_svc` / `curve_svc` / `glaze_svc` / `inspect_svc` / `cart_svc` / `warehouse_svc` / `locks_svc` / `audit_svc` / `stubs_thermo` / `stubs_humidity`  
前端页：窑次看板、测温曲线、出窑检选、釉料批次、窑车装窑、货位仓、空桩桥、操作审计

## 种子

`fixtures/seed.json` 冷启动导入；含窑炉、窑车、釉料、未封/已封窑次样例。
