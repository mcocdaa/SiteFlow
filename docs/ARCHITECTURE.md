# SiteFlow 架构说明

> Status: active | Authority: mixed (Part I user-approved; Part II ai-derived)

面向当前运行版本的单一架构文档。插件契约与分层继承细则见 [PLUGIN_DESIGN.md](PLUGIN_DESIGN.md)，Agent REST 接口见 [API_V1.md](API_V1.md)。

## Part I: User Design

*持久用户锚点（`Authority: user-approved`）：跨会话不可静默覆盖或稀释；修改前需摊明权衡并经所有者明确同意。*

1. **产品定位与零构建边界**：SiteFlow 是单容器自托管个人作品画廊与可扩展页面平台（FastAPI + SQLite WAL + Jinja2 + 原生 CSS/JS），严禁引入前端构建链或外部 CDN；界面统一单色 SVG，禁用卡通 Emoji。
2. **静态制品沙箱**：`/projects/*` 静态文件始终携带不透明源 `CSP: sandbox`；`PROJECTS_SANDBOX=false` 时拒绝启动。模板渲染页（`space` / `blog` / `resume` / `bottle`）保持 Jinja 自动转义并对 `blog` / `bottle` 施加独立严格 CSP。
3. **上传与资产净化**：ZIP 解压统一拒绝 `..`、绝对路径、符号链接、加密条目、超量条目、超限体积与高膨胀率炸弹；上传 SVG 与插件包 SVG 经 `sanitize_svg` 严格净化。
4. **单向扩展边界**：核心层（`app/surface.py`、`app/plugins/base.py`、`app/extensions/base.py` 等）严禁出现具体页面类型、插件 ID 或品牌名硬编码。
5. **鉴权、门禁与外呼防线**：管理写接口统一执行登录（或高权 Bearer 令牌）+ 同源 + CSRF 校验；改密通过 `password_version` / `project_password_version` 立即吊销旧凭证；加锁外链仅门禁通过后返回 `302`（`Cache-Control: no-store`）；外呼走 `app/og.py` 或 `mascot_chat.py` 公网与私网 IP 校验；`/api/v1/*` 强制 `Cache-Control: no-store` 且 `/api/v1/openapi.json` 需鉴权读取。

### 管理端静态作品上传

**用户确认的交互（`Authority: user-approved`）**　根管理页和空间管理页按文件显示进度。上传成功后，浅灰圆角行左侧显示绿色对勾与文件名，右侧提供复制链接、打开作品两个图标。复制成功时图标短暂变为对勾。作品列表已提供长期入口，成功行几秒后收起。失败行保留原因和重试入口。

## Part II: AI-Derived Implementation

*可替换派生实现层（`Authority: ai-derived`）：服务于 Part I；若存在更清晰简洁的实现，可直接重构替换。*

## 1. 产品模型与运行时拓扑

SiteFlow 是一个单容器自托管的个人作品画廊与可扩展页面平台（FastAPI + SQLite WAL + Jinja2 + 原生 CSS/JS，无前端构建步骤、无外部 CDN）。

```text
访客 / 管理员 / Agent
        │  HTTPS（由 Nginx / Caddy 等反向代理终止 TLS）
        ▼
┌──────────────────────────────────────────────────────────┐
│  SiteFlow 容器（非 root uid 1000，单进程 uvicorn）       │
│  FastAPI + Jinja2 + SQLite WAL + 本地文件存储            │
│    ├── /data/siteflow.db         元信息、内容、统计与令牌 │
│    ├── /data/projects/{slug}/    静态 HTML / ZIP 制品     │
│    ├── /data/media/              封面、应用媒体与插件资源 │
│    ├── /data/plugins/            已订阅声明式插件包       │
│    └── /data/secret_key          持久化会话签名密钥       │
└──────────────────────────────────────────────────────────┘
```

### 作品与应用类型

所有条目共用 `projects` 表，通过全局不可变 `slug` 暴露在 `/projects/{slug}/` 命名空间下：

| 类型 | 角色 | 展示与存储 |
|------|------|------------|
| `html` / `zip` | 静态作品（叶子） | 磁盘静态文件，响应头强制 `CSP: sandbox` 隔离执行 |
| `link` | 外部链接（叶子） | 卡片直跳或加锁后经服务端门禁 `302` 跳转 |
| `space` | 内置容器应用（可嵌套，深度 < 3） | 自动渲染子项卡片画廊，支持多种排布与扩展级联 |
| `blog` | 内置应用插件（叶子） | CommonMark + GFM + 离线 KaTeX 博客文章 |
| `resume` | 内置应用插件（叶子） | 自动保存的 JSON Resume 简历与插件隐私控制 |
| `bottle` | 内置应用插件（叶子） | 基于通用访客提交审核管道的匿名漂流瓶空间 |

### 管理端静态作品上传实现约定

两个入口共用上传模板和逻辑。传输结束后显示处理中，收到服务端返回的作品标识后才提供链接。列表刷新成功后，成功行空闲 5 秒收起，鼠标悬停或焦点在结果区内时暂停。重试仅提交选中的失败文件，多项失败时也可一起重试。复制或刷新失败不触发重新上传。[浏览器回归](../scripts/verify_usability_ui.js)覆盖批量上传、结果操作与重试。

## 2. 数据模型（SQLite WAL）

启动时由 `app/store.py` 自动建表与增量列迁移（开启 `WAL`、`foreign_keys=ON`、`busy_timeout=5000`）：

- `projects`：作品与应用的统一树形表（`id`、`slug`、`type`、`parent_id`、`title`、`description`、`url`、`entry`、`cover`、`content` JSON、`pinned`、`sort_order`、`visible`、`password_hash`、`project_password_version`、`created_at`、`updated_at`）。同一父级内按 `pinned DESC, sort_order ASC, created_at DESC` 排序；删除父级时级联清理子项与磁盘文件。
- `admin`：单管理员账号密码哈希与 `password_version`（改密立即吊销全部旧会话）。
- `site_settings`：全站键值配置（包括 `site_extensions` 全站默认扩展层）。
- `daily_visitors`：按 UTC 日期与匿名访客哈希去重的 PV/UV 统计。
- `visitor_submissions` / `visitor_ip_bans`：通用访客提交审核队列与按 IP 哈希封禁记录。
- `api_tokens`：细粒度可吊销 API 令牌（`sft_` 前缀，仅存储 SHA-256 哈希、权限 Scope 与可选 `allowed_slugs` 树级作用域）。

## 3. 应用插件与扩展边界

核心层与具体页面类型、具体插件严格解耦，依赖方向始终单向指向通用契约：

```text
app/plugins/{space,blog,resume,bottle}  ──▶  app/plugins/base.py + app/surface.py
app/extensions/{mascot,space_layout,...} ──▶  app/extensions/base.py + app/surface.py
外部声明式插件包 (siteflow-plugins)       ──▶  app/extensions/pack_schema.py + pack_validator.py
```

1. **应用注册表（`app/plugins/registry.py`）**：每个内置应用实现 `AppPlugin` 协议（声明 `capabilities`、`pages`、`media_namespace`、`content_label`、内容解析/补丁方法、`surface()` 与可选 `assistant_defaults`）。通用服务层（`app/project_service.py`）与扩展基类只按协议和能力位调度，不硬编码具体页面类型或插件名称。
2. **能力位与三层继承（`app/extensions/inheritance.py`）**：扩展通过 `requires` / `excludes` 能力位自动匹配适用页面；配置沿「全站默认 → 父空间（`cascade=true`）→ 当前页面」三层折叠，支持 `inherit / override / disabled` 三态与服务端密钥安全继承。
3. **声明式插件包管线**：由 `pack_schema.py`（契约与 `export_pack_contract()`）、`pack_extension.py`（运行时加载与缓存）、`pack_validator.py`（解压/清单/SVG/JS 校验及独立 CLI `python -m app.extensions.pack_validator`）与 `pack_lifecycle.py`（订阅/同步/卸载清理）组成。卸载时动态遍历全部可扩展页面类型清理配置与残余媒体。
4. **悬浮组件避让契约**：基础样式 `app/static/css/app.css` 在 `:root` 暴露四个通用角落偏移变量（`--sf-corner-{br,bl,tr,tl}-offset`，默认 `0px`）。占据角落的扩展（如看板娘）更新对应变量，其他悬浮插件通过 `calc(... + var(--sf-corner-br-offset, 0px))` 自动避让，无需耦合任何具体插件类名。

## 4. 安全边界

1. **静态制品沙箱**：`/projects/*` 静态文件始终携带不透明源 `CSP: sandbox`；`PROJECTS_SANDBOX=false` 时应用拒绝启动。模板渲染页（`space` / `blog` / `resume` / `bottle`）保持 Jinja 自动转义并对 `blog` / `bottle` 施加独立严格 CSP。
2. **上传与资产净化**：ZIP 解压统一拒绝 `..`、绝对路径、符号链接、加密条目、超量条目、超限体积与高膨胀率炸弹；上传 SVG 与插件包 SVG 经 `sanitize_svg` 严格净化。
3. **鉴权与门禁失效**：管理写接口统一执行登录（或 Bearer 令牌）+ 同源 + CSRF 校验；修改 `ADMIN_PASSWORD` 或单作品访问密码分别通过 `password_version` / `project_password_version` 立即吊销旧凭证。加锁外链仅在门禁通过后返回 `302`（`Cache-Control: no-store`）。
4. **外呼与公开提交防护**：平台外呼（OG、封面、插件包归档）走 `app/og.py`、LLM 外呼走 `app/extensions/mascot_chat.py`，均强制公网校验、私网 IP 拦截、超时与大小上限。公开访客提交路由强制同源校验、默认先审后发、防混淆禁链与按 `ip_hash` 限频封禁。
5. **Agent API 隔离**：`/api/v1/*` 强制 `Cache-Control: no-store`，`/api/v1/openapi.json` 需鉴权访问（默认关闭根 `/docs` `/redoc` `/openapi.json`）；非管理员或受限作用域 DB 令牌一律拒绝 `/api/admin/*` 并执行子树逃逸校验。
