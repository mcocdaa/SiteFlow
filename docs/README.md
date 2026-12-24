# SiteFlow 文档与决策总账

本仓库全部用户确认锚点与活跃设计/运维文档的唯一入口。进行任何架构调整、契约变更、安全配置修改或线上运维前，先核销本页。

## 用户确认锚点（`Authority: user-approved`）

以下为仓库所有者拍板的持久约束。严禁静默覆盖或稀释；如需调整，必须先摊明权衡并经所有者明确同意。

| 领域 | 持久决策 / 锚点 | 适用范围 | 确认日期 | 权威文档 |
| --- | --- | --- | --- | --- |
| 静态沙箱 | `/projects/*` 静态制品强制携带 `CSP: sandbox`（`PROJECTS_SANDBOX=false` 拒绝启动）；模板页保持 Jinja 自动转义，`blog`/`bottle` 维持独立严格 CSP。 | 全部静态制品与模板页 | 2026-04-01 | [ARCHITECTURE.md](ARCHITECTURE.md#part-i-user-design) |
| ZIP / SVG 与外呼安全 | ZIP 解压拒绝 `..`、绝对路径、符号链接、加密条目与高膨胀率炸弹；头像与插件包 SVG 经 `sanitize_svg` 净化；外呼走公网 HTTPS + 私网 IP 校验。 | 上传、插件包与外呼链路 | 2026-04-01 | [ARCHITECTURE.md](ARCHITECTURE.md#part-i-user-design) |
| 零构建与零 CDN | 前端采用原生 CSS/JS + Jinja2，严禁引入前端构建打包链或外部 CDN；界面统一单色 SVG，禁用卡通 Emoji。 | 全站前端与插件包 | 2026-04-01 | [ARCHITECTURE.md](ARCHITECTURE.md#part-i-user-design) |
| `PageSurface` 协议 | 核心层单向解耦具体页面类型与插件 ID；扩展按 `requires`/`excludes` 能力位声明；数据提供方按 `audience` 自行负责隐私脱敏。 | `app/surface.py`、插件与扩展 | 2026-06-15 | [PLUGIN_DESIGN.md](PLUGIN_DESIGN.md#part-i-user-design) |
| `pack-contract.json` SSoT | 外部插件包仅包含声明式 JSON 清单与白名单静态资产，禁止远程执行代码；跨仓校验契约由 `pack_schema.py` 导出至 `siteflow-plugins/schema/pack-contract.json`。 | 外部声明式插件包 | 2026-06-20 | [PLUGIN_DESIGN.md](PLUGIN_DESIGN.md#part-i-user-design) |
| Agent API 与鉴权隔离 | DB 令牌（`sft_`）仅存 SHA-256 哈希；`/api/v1/*` 强制 `Cache-Control: no-store` 且 `/api/v1/openapi.json` 需鉴权；改密立即吊销旧会话/门禁；`secret_fields` 绝不明文下发前端。 | 管理接口与 `/api/v1/*` | 2026-06-25 | [API_V1.md](API_V1.md) |
| 静态作品上传交互 | 根管理页与空间管理页按文件显示进度；成功行展示绿色对勾、文件名与复制/打开图标并在空闲后自动收起；失败行保留原因与重试入口。 | 管理端上传交互 | 2026-12-20 | [ARCHITECTURE.md](ARCHITECTURE.md#管理端静态作品上传) |

## 活跃文档路由表

仓库内全部受追踪设计、契约与运维文档均在此索引，并附带具体阅读触发时机。

| 文档 | Status | Authority | 何时阅读（触发条件） |
| --- | --- | --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | `active` | `mixed (Part I user-approved; Part II ai-derived)` | 修改运行时拓扑、SQLite WAL 数据表、应用/扩展边界、安全红线或上传交互前阅读。 |
| [PLUGIN_DESIGN.md](PLUGIN_DESIGN.md) | `active` | `mixed (Part I user-approved; Part II ai-derived)` | 新增或修改页面类型、`PageSurface` 契约、能力位、三层继承、声明式插件包或 `pack-contract.json` 前阅读。 |
| [API_V1.md](API_V1.md) | `active` | `mixed (Part I user-approved; Part II ai-derived)` | 新增/调整 `/api/v1/*` 接口、令牌 Scope、项目子树作用域或错误码契约前阅读。 |
| [deployment.md](deployment.md) | `active` | `user-approved` | 调整 Docker Compose、反向代理、环境变量默认值或 HTTPS/Cookie 部署配置前阅读。 |
| [operations.md](operations.md) | `active` | `user-approved` | 执行数据备份、镜像升级、故障排查或打 `v*` tag 发布镜像前阅读。 |
| [PLUGIN_IDEAS.md](PLUGIN_IDEAS.md) | `active` | `ai-derived` | 规划后续可选扩展插件或查阅非约束性创意备忘时参考（非既定约束）。 |
| [index.md](index.md) | `active` | `ai-derived` | 查阅面向外部读者的完整目录总览（含根 README 与生态链接）时使用。 |
| [deploy/README.md](../deploy/README.md) | `active` | `user-approved` | 修改服务器无源码镜像部署脚本（`init.sh` / `stop.sh`）前阅读。 |
