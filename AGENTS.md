# AGENTS.md

SiteFlow：Docker 化个人作品画廊与可扩展页面平台（FastAPI + SQLite WAL + Jinja2，零前端构建）。
架构与安全边界见 `docs/ARCHITECTURE.md`，插件契约见 `docs/PLUGIN_DESIGN.md`，Agent API 见 `docs/API_V1.md`，用户文档见 `README.md` / `README_CN.md`。界面文案与测试断言使用中文，前端同步维护 `app/static/js/i18n.js` 中英双语键。

## 命令

```bash
uv sync --frozen --extra dev                  # 首次准备（以 uv.lock 为准）
./scripts/check.sh                            # 提交前全量门禁（pytest/ruff/mypy/JS/i18n/deps）
uv run --frozen pytest -q                     # 单项测试
uv run --frozen python -m app.extensions.pack_validator ../siteflow-plugins --json
uv run --frozen python -m app.extensions.pack_validator --export-contract ../siteflow-plugins/schema/pack-contract.json
ADMIN_PASSWORD=dev DATA_DIR=./data COOKIE_SECURE=false uv run uvicorn app.main:app --reload --port 8000
```

## 目录职责

| 路径 | 职责 |
|------|------|
| `app/main.py` `app/routes.py` | `create_app()` 工厂、安全响应头中间件、router 聚合 |
| `app/views.py` `app/admin.py` | 公开画廊/制品/门禁/搜索 与 `/admin`、`/api/admin/*` 管理端 |
| `app/api_v1.py` `app/tokens.py` | Agent `/api/v1/*` REST 接口、鉴权 OpenAPI、`sft_` 细粒度可吊销令牌 |
| `app/project_service.py` | 项目、博客文章/媒体、内容补丁、部署、扩展与审核的共享服务层 |
| `app/deps.py` `app/auth.py` | `DbSession`/`AdminConfig`/`ApiAuth`、CSRF、限流、密码版本失效校验 |
| `app/store.py` `app/models.py` | SQLite WAL 初始化、迁移、查询排序与 `Project` 模型 |
| `app/surface.py` | `PageSurface` 协议（`SurfaceMeta`/`SurfaceItem`/`Audience`/`Capability`） |
| `app/plugins/` | `base.py` `AppPlugin` 协议、`registry.py` 注册表与 `space`/`blog`/`resume`/`bottle` 实现 |
| `app/extensions/` | `base.py` 协议、`inheritance.py` 三层继承、`registry.py` 调度、`builtins.py` 注册、内置扩展（`mascot.py`/`mascot_chat.py`/`space_layout.py` 等） |
| `app/extensions/pack_*.py` | 声明式插件包模块：`pack_schema.py`（契约与 `export_pack_contract`）、`pack_extension.py`（运行时）、`pack_validator.py`（校验与 CLI）、`pack_lifecycle.py`（订阅/同步/卸载）、`packs.py` 门面 |
| `app/submissions.py` `app/og.py` `app/uploads.py` | 访客提交审核与封禁、SSRF 安全外呼、ZIP 防炸弹解压与 SVG 净化 |
| `app/stats.py` `app/templating.py` `app/static/` `app/templates/` | PV/UV 统计、内容哈希 `static_url`、零构建原生 CSS/JS（含 `i18n.js`、离线 KaTeX）与模板 |
| `tests/` | 流程/安全/应用/PageSurface/继承/插件包/架构边界回归测试（`conftest.py` 隔离数据目录） |

## 工程约定

- Python 3.12+，行宽 110；依赖同步维护 `pyproject.toml`、`uv.lock`、`requirements.txt` 与 `requirements-dev.txt`。
- 路由默认同步 `def`；仅需 `await` 的上传或流式接口用 `async def`（禁止阻塞 IO）；数据库一律经 `DbSession` 注入。
- 平台外呼走 `app/og.py`，LLM 外呼沿用 `mascot_chat.py` 的公网 HTTPS 与私网 IP 校验。
- 通用核心层（`app/surface.py`、`app/plugins/base.py`、`app/extensions/{base,inheritance,registry,pack_*,packs}.py`、`app/project_service.py`）禁止出现具体页面类型、插件 ID 或品牌名硬编码（由 `tests/test_architecture_boundaries.py` 强制守护）。
- 修改插件包契约（白名单、限额、正则、能力位）后，同步导出 `siteflow-plugins/schema/pack-contract.json` 并运行 `pack_validator` 校验。
- 保持 `app/static/js/i18n.js` 中 `zh` / `en` 键 100% 对齐；界面统一单色 SVG，禁用卡通 Emoji；源码不写冗余注释；模板不引 CDN，不引入前端构建步骤。

## 安全红线（改动必须保持）

1. `/projects/*` 静态文件持续携带 `CSP: sandbox`（`PROJECTS_SANDBOX=false` 拒绝启动）；模板页面保持 Jinja 自动转义，`blog`/`bottle` 保持独立严格 CSP。
2. ZIP 解压拒绝 `..`、绝对路径、符号链接、加密条目、超量/超限与高膨胀率炸弹；头像与插件包 SVG 必须经 `sanitize_svg` 净化。
3. 管理写接口必须经过 `admin_api`（登录或高权 Bearer 令牌 + 同源 + CSRF）；嵌套父级必须服务端校验为 `leaf=False` 应用且深度 < 3。
4. 改密立即失效旧会话/门禁：`ADMIN_PASSWORD` 校验 `password_version`，单作品密码通过 `project_password_version` 在 views、mascot chat 与 bottle API 全链路校验。
5. 加锁外链非管理员视角仅暴露 `/projects/{slug}/`，门禁通过后返回 `302` 且带 `Cache-Control: no-store`。
6. 公开访客提交端点（如 `/api/projects/{slug}/bottle/*`）强制同源、默认 `pending` 先审后发、`submissions.contains_link` 防混淆禁链、按 `ip_hash` 限频封禁及可见性/门禁校验。
7. 插件 `secret_fields` 仅服务端存储与跨层合并，绝不明文下发前端。
8. DB 令牌（`api_tokens`）仅存 SHA-256 哈希，明文仅创建时返回一次；非 admin 或受限令牌拦截 `/api/admin/*`（403）并做子树逃逸校验；`/api/v1/*` 强制 `Cache-Control: no-store`，`/api/v1/openapi.json` 需鉴权读取（保持根 `/docs` `/redoc` `/openapi.json` 关闭）。
