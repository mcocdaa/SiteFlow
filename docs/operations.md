# 运维

> Status: active | Authority: user-approved

## 数据与备份

数据全部位于 `./data`（容器内 `/data`）：

```
data/
├── siteflow.db            # SQLite（WAL）
├── secret_key             # 会话签名密钥
├── projects/{slug}/...    # 作品文件
└── media/covers/*.webp    # 封面
```

备份：停止容器后整体拷贝 `data/`，或在线执行 `sqlite3 data/siteflow.db ".backup ..."`。

## 升级

```bash
git pull
./scripts/start.sh         # 重新构建并滚动替换容器
./scripts/stop.sh          # 停止
```

镜像升级不触碰挂载卷；`secret_key` 不变则管理员会话在重启后仍有效。

## 排障

| 现象 | 处理 |
|------|------|
| 启动报 `ADMIN_PASSWORD is required` | 在 `.env` 设置后重启 |
| 启动报 `PROJECTS_SANDBOX must stay true` | 不要设置 `PROJECTS_SANDBOX=false` |
| 容器 unhealthy | `docker logs siteflow`；检查 `/data` 是否可写（uid 1000） |
| 上传报 413 | 调大 `MAX_UPLOAD_MB`，同时同步反代 `client_max_body_size` |
| 页面样式/JS 404 | 静态文件随镜像发布，重建镜像 |

## 发布

```bash
git tag -a vX.Y.Z -m "SiteFlow vX.Y.Z"
git push origin vX.Y.Z
```

推送 tag 会触发 `.github/workflows/release.yml`：测试 → 本地构建并执行容器冒烟 → 推送镜像到
`ghcr.io/mcocdaa/siteflow`（semver + latest）→ 自动创建 GitHub Release（手动 `workflow_dispatch` 默认仅 dry-run + 容器冒烟，勾选 `push` 且提供 `tag` 才推送）。
版本记录维护在 [CHANGELOG.md](../CHANGELOG.md)。

用户侧升级（使用发布镜像，不本地构建）：

```bash
docker compose pull siteflow
docker compose up -d --no-build
```

`./scripts/start.sh` 默认本地 `--build`（适合改动源码后部署）。
