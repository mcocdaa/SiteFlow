# AGENTS.md

SiteFlow：单容器自托管个人作品画廊与可扩展页面平台（FastAPI + SQLite WAL + Jinja2 + 零前端构建原生 CSS/JS）。界面文案与测试断言使用中文，同步维护 `app/static/js/i18n.js` 中英双语键。

## 必读入口与上层检查

- **文档与决策总账**：[docs/README.md](docs/README.md) — **做任何架构、契约、安全或运维决策前先读**（含全部 `user-approved` 用户锚点与活跃文档阅读触发条件）。
- **上层 / 伞形工作区检查**：基于目录的规则加载器会在 `.git` 边界停止；跨仓联调、插件包契约同步或发布前，先执行 `git rev-parse --show-superproject-working-tree`（或向上检查父目录）确认是否存在上层 `AGENTS.md`。

## 常用验证命令

```bash
uv sync --frozen --extra dev                  # 首次准备（以 uv.lock 为准）
./scripts/check.sh                            # 提交前全量门禁（lock/repo/pytest/ruff/mypy/JS）
uv run --frozen --extra dev pytest -q         # 单元测试
uv run --frozen python -m app.extensions.pack_validator ../siteflow-plugins --json
uv run --frozen python -m app.extensions.pack_validator --export-contract ../siteflow-plugins/schema/pack-contract.json
ADMIN_PASSWORD=dev DATA_DIR=./data COOKIE_SECURE=false uv run uvicorn app.main:app --reload --port 8000
```

## 不可妥协的本地不变量

1. **静态沙箱与资产安全**：`/projects/*` 持续携带 `CSP: sandbox`（`PROJECTS_SANDBOX=false` 拒绝启动）；ZIP 拒绝穿越/软链/加密/炸弹；SVG 经 `sanitize_svg` 净化；外呼走 `app/og.py` 或 `mascot_chat.py` 公网校验。详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#part-i-user-design)。
2. **核心与插件单向解耦**：通用核心层（`app/surface.py`、`app/plugins/base.py`、`app/extensions/{base,inheritance,registry,pack_*,packs}.py`、`app/project_service.py`）禁止硬编码具体页面类型、插件 ID 或品牌名（由 `tests/test_architecture_boundaries.py` 强制守护）。修改插件包契约后必须同步导出 `../siteflow-plugins/schema/pack-contract.json`。详见 [docs/PLUGIN_DESIGN.md](docs/PLUGIN_DESIGN.md#part-i-user-design)。
3. **鉴权、门禁与密钥边界**：管理写接口必过 `admin_api`（登录/高权令牌 + 同源 + CSRF）；嵌套父级服务端校验为 `leaf=False` 且深度 < 3；改密通过 `password_version` / `project_password_version` 立即吊销旧凭证；加锁外链仅门禁通过后 `302` + `no-store`；`secret_fields` 绝不明文下发前端；DB 令牌仅存 SHA-256 哈希，`/api/v1/*` 强制 `Cache-Control: no-store` 且 `/api/v1/openapi.json` 需鉴权（关闭根 `/docs` `/redoc` `/openapi.json`）。详见 [docs/API_V1.md](docs/API_V1.md)。
4. **零构建与前端规范**：严禁引入前端构建链或外部 CDN；保持 `app/static/js/i18n.js` `zh`/`en` 键 100% 对齐；界面使用单色 SVG、原生 `<dialog>.showModal()` 与统一顶层 `popover="manual"` 提示（`tooltip.js`），禁用卡通 Emoji。
5. **代码与依赖约定**：Python 3.12+、行宽 110；同步维护 `pyproject.toml`、`uv.lock`、`requirements.txt` 与 `requirements-dev.txt`；路由默认同步 `def`（仅上传/流式 `await` 用 `async def`），DB 一律经 `DbSession` 注入。
6. **文档卫生**：所有受追踪 `docs/*.md` 首 10 行声明 `Status:` 与 `Authority:` 并在 [docs/README.md](docs/README.md) 索引；规则只在一处定义，其余位置链接。

## 按需查阅文档

- 架构拓扑、数据模型与上传交互 → [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- `PageSurface` 契约、能力位、三层继承与外部插件包 → [docs/PLUGIN_DESIGN.md](docs/PLUGIN_DESIGN.md)
- `/api/v1/*` REST 接口与令牌作用域 → [docs/API_V1.md](docs/API_V1.md)
- Docker 部署、反代、备份与 `v*` tag 发布 → [docs/deployment.md](docs/deployment.md) / [docs/operations.md](docs/operations.md)
