# Caddy 配置（caddy）

提供生产与开发环境的反向代理、静态站点托管以及图片站直读与缩略图路径重写。

## 功能与配置说明

### 生产配置 `Caddyfile`

| 站点 | 作用 |
| --- | --- |
| `image.wind-watcher.cn` | 直接读取 `/home/bilin/BilinSpace/images` 提供原图与缩略图，长缓存；不经过 Flask |
| `server.wind-watcher.cn` | 反向代理到 `127.0.0.1:5000`（API、接口文档、后台接口） |
| `wind-watcher.cn` / `www.wind-watcher.cn` | `/api/*`、`/sitemap.xml`、`/robots.txt` 反代到 Flask，其余由 `/home/bilin/BilinSpace/bilin-frontend` 提供并回退 `/index.html` |
| `admin.wind-watcher.cn` | `/api/*` 反代到 Flask，其余由 `/home/bilin/BilinSpace/bilin-admin` 提供管理端静态资源并回退 `/index.html` |

图片站保留了 `Access-Control-Allow-Origin: *`，交互点图片的 alpha 通道命中检测需要读取跨域图片像素，部署时不要删除该响应头。

图片路径规则（磁盘按 `aa/bb/<hash>.<ext>` 两级目录保存）：

- 原图 URL `https://image.wind-watcher.cn/<hash>.<ext>` → `/<hash前2位>/<hash第3-4位>/<hash>.<ext>`
- 缩略图 URL `https://image.wind-watcher.cn/t/200/<hash>.webp` → `.../<hash>_200.webp`
- 缩略图 URL `https://image.wind-watcher.cn/t/400/<hash>.webp` → `.../<hash>_400.webp`

该规则与后端 `app/services/images.py` 的落盘结构一致，确保后端写盘后 Caddy 可直接读取。

### 开发配置 `Caddyfile.dev`

关闭管理员与自动 HTTPS，监听本地端口：

| 端口 | 作用 |
| --- | --- |
| `:8081` | 图片站，根目录 `D:/守望者的麦田/mx-space/bilin/images`，包含与生产一致的路径重写 |
| `:8082` | 前端构建产物 `bilin-frontend/build/client`，`/sitemap.xml`、`/robots.txt` 反代到 `5000` |
| `:8083` | 管理端构建产物 `bilin-admin/dist` |
| `:8084` | 可选：直接反代 API 到 `127.0.0.1:5000` |

`Caddyfile.dev` 中的根目录为 Windows 路径，换系统时需同步修改。

### 生产目录约定

```text
/home/bilin/BilinSpace/
├─ bilin-frontend/   # bilin-frontend/build/client 的内容
├─ bilin-admin/      # bilin-admin/dist 的内容
├─ images/           # 后端容器挂载的图床目录（Caddy 直接读取）
├─ database/         # SQLite（bilin.db）、backups/ 与 Celery beat 调度文件
├─ logs/             # 后端容器日志
└─ redis/            # Redis AOF 持久化目录
```

## 使用方式

### 本地调试

使用仓库内 `caddy.exe`（或自行安装 Caddy）：

```bash
cd caddy

# 校验配置
./caddy.exe validate --config Caddyfile.dev

# 启动开发网关（前台运行）
./caddy.exe run --config Caddyfile.dev
```

启动后：

- 图片服务：`http://localhost:8081`（后端管理端「图床」设定中将 `image.base_url` 配为它）
- 前端静态预览：`http://localhost:8082`（需先 `npm run build`）
- 管理端静态预览：`http://localhost:8083`（需先 `npm run build`）
- API 代理：`http://localhost:8084`

日常开发前端/管理端建议仍使用 `npm run dev`（5173/5174），由 Vite 代理 `/api`；本地需要验证生产构建或图片/缩略图规则时再启动 `Caddyfile.dev`。

### 部署方式

1. 准备生产目录与静态文件：

```bash
mkdir -p /home/bilin/BilinSpace/{bilin-frontend,bilin-admin,images,logs,redis} /home/bilin/BilinSpace/database/backups

# 前台构建（Linux / macOS 示例）
mkdir -p /home/bilin/BilinSpace/{bilin-frontend,bilin-admin,images,logs,redis} /home/bilin/BilinSpace/database/backups
VITE_API_BASE_URL=https://server.wind-watcher.cn npm ci
VITE_API_BASE_URL=https://server.wind-watcher.cn npm run build
cp -r build/client/. /home/bilin/BilinSpace/bilin-frontend/

# 管理端构建
cp -r build/client/. /home/bilin/BilinSpace/bilin-frontend/
VITE_API_BASE_URL=https://server.wind-watcher.cn \
VITE_FRONTEND_URL=https://wind-watcher.cn \
npm ci
VITE_API_BASE_URL=https://server.wind-watcher.cn \
VITE_FRONTEND_URL=https://wind-watcher.cn \
npm run build
cp -r dist/. /home/bilin/BilinSpace/bilin-admin/
```

cp -r dist/. /home/bilin/BilinSpace/bilin-admin/

```bash
cd ../bilin-server
cp .env.example .env
# 修改 SECRET_KEY、ADMIN_SECRET_KEY、OWNER_*、域名与 CORS 等配置
docker compose up -d --build
```

Compose 会启动 `init`、`api`、`worker`、`beat`、`redis`，其中 `api` 只监听 `127.0.0.1:5000`；`DATABASE_URL`、`IMAGE_ROOT`、`REDIS_URL` 等容器内路径已由 Compose 覆盖。

3. 将 `Caddyfile` 部署到服务器（Linux 常见路径 `/etc/caddy/Caddyfile`），确认域名 A/AAAA 记录指向服务器，并放行 80/443 端口（Caddy 自动申请 HTTPS 证书）。如还反代 OpenList 等其他服务，直接在同一份 Caddyfile 中增加站点块即可。
4. 校验并重载：

```bash
caddy validate --config /etc/caddy/Caddyfile
caddy reload --config /etc/caddy/Caddyfile
```

Windows 也可直接使用仓库内二进制前台运行：

```bash
./caddy.exe validate --config Caddyfile
./caddy.exe run --config Caddyfile
```

5. 图片目录需允许后端容器写入（`IMAGE_ROOT=/data/images`）且 Caddy 进程可读，必要时执行 `chmod -R a+rX /home/bilin/BilinSpace/images /home/bilin/BilinSpace/bilin-frontend /home/bilin/BilinSpace/bilin-admin`；同时确保后端 `.env` 中 `IMAGE_BASE_URL=https://image.wind-watcher.cn`、`CORS_ORIGINS` 等域名配置与 Caddy 站点一致。
