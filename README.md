# 概述
这里是一个个人空间网站，采用**前端、管理端、API端**分离架构，并集成图床功能，支持图片上传、缩略图生成等操作。

已实现：常规首页与图片首页、说说、随笔（博客）、相册、足迹、游戏等展示模块，并为每个模块设计了不同的风格。

此处为API端，请配合[前端](https://github.com/libin47/bilin-frontend)与[管理后台](https://github.com/libin47/bilin-admin)进行使用。

展示图请参见前端与管理后台项目中。



# 后端服务（bilin-server）

基于 Flask + flask-smorest（OpenAPI）+ SQLAlchemy/SQLite + Marshmallow + Flask-Migrate 构建的 API 服务，生产使用 Waitress 运行，异步与定时任务使用 Celery + Redis，图片由宿主机 Caddy 直接读盘提供访问。

## 已完成功能清单

### 基础与账号

- 统一响应包络 `{"code":0,"message":"ok","data":...}`，接口前缀 `/api/v1`，提供 `/api/v1/health` 健康检查。
- 主人 / 游客账号体系：Argon2 密码哈希、登录失败锁定与限流、邮箱验证码注册、一次性重置密码、访问权限解锁、独立的前台 / 后台会话 Cookie。
- 前后台 CSRF 校验、安全响应头、后台登录限流与操作权限隔离。

### 公开内容

- 站点配置、模块副标题、导航、SEO 配置动态下发。
- 首页：静态首页数据与图片首页主题 / 交互点数据；交互点采用中心点 `x/y` + `scale`，并返回底板与交互点图片原始宽高。
- 随笔：分类、书架、时间线、详情、上下篇、关联足迹筛选、访问权限控制；创建与编辑时间支持自定义。
- 相册：相册 → 卷 → 图片 / 文字便笺三级结构、卷内排序、封面与拼贴预览、卷访问量、受限卷答题解锁；图片条目返回 EXIF 信息。
- 游戏：状态（含「想玩」）、标签、评分维度、游玩平台、封面 / 横幅抓取与归档、列表与详情。
- 足迹与行程：行程封面、足迹排序与关联、本地 GeoJSON 行政区划兜底、国家 / 省 / 市地图下钻数据。
- 说说、友链、收藏与站点、关于页与自定义页面、全站搜索。
- 评论系统：嵌套回复、评论状态（正常 / 未读 / 垃圾）、权限继承、屏蔽词、IP / 归属地 / UA 记录、邮件通知规则。
- 访问统计：实时访问明细、每日 PV / UV / IP UV / 页面排行 / 地区分布。
- 图片附件与正文图片引用、动态 `sitemap.xml` / `robots.txt`。

### 管理后台接口

- 仪表盘统计、访问统计、任务与日志。
- 随笔 / 分类 / 相册 / 卷 / 图片条目（含 EXIF、描述、日期、文字便笺）/ 页面 / 游戏 / 足迹 / 行程 / 评论 / 友链 / 收藏 / 站点 / 说说 / 用户管理。
- 首页设置：静态首页背景、图片首页主题、交互点（中心点 + 缩放系数，支持悬停图与点击图）。
- 图床管理：图片扫描、缩略图、引用保护删除、忽略标记；「所有图片」支持按卷、引用类型、引用对象名称组合筛选；未处理 / 未落库接口传入非法筛选参数返回 422。
- 图像主色调与 LQIP 元数据；图片尺寸上限 12000×12000、单张上限 20MB。
- 系统与备份：数据库备份 / 恢复、日志查看、异步任务记录、旧系统数据导入、图床地址批量替换（仅替换随笔正文与游戏评测正文中的图片地址，保留完整子路径与扩展名，支持预览与执行）。
- 9 组站点设定：主人信息、网站设置、模块副标题、备案与 SEO、邮箱、评论、图床、地图、游戏；敏感 Key / 密码只写不读。

### 图床与异步任务

- 图片按 hash 落盘为 `aa/bb/<hash>.<ext>`，生成 200 / 400 WebP 缩略图，写入 `DB` 引用与元数据；Flask 只负责写入，Caddy 直接读取图片目录。
- 上传、删除、扫描、标记、缩略图生成按图片 hash 使用 Redis 互斥锁，Redis 不可用时降级。
- Celery 任务：缩略图生成、图床扫描、游戏封面抓取、邮件发送、访问日志归档、数据库备份。
- 定时任务（Asia/Shanghai）：每日 03:00 数据库备份、每日 00:05 访问日志归档、每周日 04:00 图床扫描。
- 未配置 Redis 时任务自动退化为同步执行（eager 模式）。

### 文档与运维

- 本地 Swagger UI：`/api/docs`，OpenAPI JSON：`/api/openapi.json`。
- `export_openapi.py` 导出契约供前台 / 管理端生成类型。
- `init-system` 幂等初始化数据库、系统相册、默认卷、主人账号与默认配置；`restore-db` 从备份恢复。
- 版本信息：API 版本通过 `.env` 的 `APP_VERSION` 独立配置，随站点配置与健康检查接口下发。
- 日志轮转、备份保留策略、Docker Compose 一键部署配置。

## 目录结构

```text
bilin-server/
├─ app/
│  ├─ __init__.py           # 应用工厂、扩展与蓝图注册
│  ├─ config.py             # 环境变量与默认配置
│  ├─ extensions.py         # db / migrate / cors / limiter / celery
│  ├─ celery_app.py         # Celery 独立入口（加载配置并注册任务）
│  ├─ cli.py                # init-system、restore-db 等命令
│  ├─ api/                  # 公开接口、管理接口、SEO 路由
│  ├─ models/               # SQLAlchemy 模型
│  ├─ schemas/              # Marshmallow 序列化与校验
│  ├─ services/             # 业务逻辑（内容、图片、备份、导入、地图等）
│  ├─ tasks/                # Celery 任务
│  ├─ utils/                # 认证、CSRF、错误处理、日志、安全响应头
│  └─ static/swagger-ui/    # 本地托管的 Swagger UI 资源
├─ data/geo/                # 本地行政区划 GeoJSON
├─ instance/                # 运行时 SQLite 数据库、日志、备份
├─ migrations/              # Alembic 数据库迁移
├─ scripts/export_openapi.py
├─ tests/                   # pytest 测试
├─ Dockerfile
├─ .dockerignore
├─ docker-compose.yml       # init / api / worker / beat / redis
├─ openapi.json
├─ requirements.txt
├─ .env.example
└─ wsgi.py
```

## 快速部署方案

推荐使用 **Docker Compose 运行后端 + 宿主机原生 Caddy 作为统一入口**。前端与管理端只构建静态文件交给 Caddy，Caddy 同时可反代 OpenList 等其他服务。

### 1. 准备宿主机目录

```bash
mkdir -p /home/bilin/BilinSpace/{bilin-frontend,bilin-admin,images,logs,redis} /home/bilin/BilinSpace/database/backups
```

### 2. 配置环境变量

```bash
cd bilin-server
cp .env.example .env
```

至少修改：

- `SECRET_KEY`、`ADMIN_SECRET_KEY`：足够长的随机字符串；
- `OWNER_EMAIL`、`OWNER_PASSWORD`、`OWNER_NICKNAME`：首次初始化主人账号，密码只在首次创建时生效；
- `FRONTEND_ORIGIN=https://wind-watcher.cn`；
- `ADMIN_ORIGIN=https://admin.wind-watcher.cn`；
- `CORS_ORIGINS=https://wind-watcher.cn,https://www.wind-watcher.cn,https://admin.wind-watcher.cn`；
- `IMAGE_BASE_URL=https://image.wind-watcher.cn`。

Compose 会自动覆盖容器内路径与运行参数：`DATABASE_URL=sqlite:////app/instance/bilin.db`、`IMAGE_ROOT=/data/images`、`BACKUP_DIR=/app/instance/backups`、`LOG_DIR=/app/logs`、`REDIS_URL=redis://redis:6379/1`、`CELERY_BROKER_URL=redis://redis:6379/1`、`CELERY_TASK_ALWAYS_EAGER=false`、`COOKIE_SECURE=true`、`DEV_EXPOSE_CODES=false`，无需手动改成容器路径；宿主机实体目录通过 volumes 映射到这些容器内路径。

### 3. 启动后端

```bash
docker compose up -d --build
docker compose logs -f init api
```

Compose 服务：

| 服务 | 说明 |
| --- | --- |
| `init` | 一次性执行 `flask --app wsgi:app init-system`，成功后退出 |
| `api` | Waitress 监听 `0.0.0.0:5000`，仅映射到宿主机 `127.0.0.1:5000` |
| `worker` | Celery worker，默认 `--concurrency=1` |
| `beat` | Celery beat，调度备份 / 归档 / 扫描任务 |
| `redis` | Redis 7，AOF 持久化到 `/home/bilin/BilinSpace/redis` |

验证健康检查：

```bash
curl http://127.0.0.1:5000/api/v1/health
```

### 4. 部署静态文件与 Caddy

在仓库根目录构建前端与管理端，分别将 `bilin-frontend/build/client/`、`bilin-admin/dist/` 同步到 `/home/bilin/BilinSpace/bilin-frontend`、`/home/bilin/BilinSpace/bilin-admin`；将 [caddy/Caddyfile](../caddy/Caddyfile) 部署到宿主机 `/etc/caddy/Caddyfile` 并重载。完整步骤见 [caddy/README.md](../caddy/README.md)。

### 5. 升级、备份与恢复

```bash
# 更新镜像并重启
docker compose up -d --build

# 查看服务状态
docker compose ps

# 数据库备份保存在 /home/bilin/BilinSpace/database/backups，也可在后台「系统与备份」中操作
# 从备份恢复（需 --yes 确认）
docker compose exec api flask --app wsgi:app restore-db <备份文件名> --yes
```

持久化目录：

- `/home/bilin/BilinSpace/database`：SQLite（`bilin.db`）、备份（`backups/`）、Celery beat 调度文件，容器内映射到 `/app/instance`；
- `/home/bilin/BilinSpace/images`：图床原图与缩略图，容器内映射到 `/data/images`；
- `/home/bilin/BilinSpace/logs`：运行日志，容器内映射到 `/app/logs`；
- `/home/bilin/BilinSpace/redis`：Redis AOF 数据，容器内映射到 `/data`。
不使用 Docker 时：

```bash
cd bilin-server
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m flask --app wsgi:app init-system
python -m waitress --listen=127.0.0.1:5000 wsgi:app
```

需要异步任务时另行运行 `celery -A app.celery_app:celery worker --concurrency=1` 与 `celery -A app.celery_app:celery beat --schedule=instance/celerybeat-schedule`，并将 `REDIS_URL` 指向可用 Redis。

## 开发调试步骤

### 环境准备

```bash
cd bilin-server
python -m venv .venv
# Windows Git Bash
.venv/Scripts/python.exe -m pip install -r requirements.txt
# Linux / macOS
source .venv/bin/activate && pip install -r requirements.txt
```

复制 `.env.example` 为 `.env`，开发环境至少确认 `SECRET_KEY`、`OWNER_EMAIL`、`OWNER_PASSWORD`、`IMAGE_ROOT`、`IMAGE_BASE_URL`。本地未启动 Redis 时可以保持 `REDIS_URL=` 为空，Celery 会按 eager 模式同步执行。

### 初始化数据库并启动

```bash
# Windows
.venv/Scripts/python.exe -m flask --app wsgi:app init-system
.venv/Scripts/python.exe -m flask --app wsgi:app run --debug --port 5000

# Linux / macOS
.venv/bin/python -m flask --app wsgi:app init-system
.venv/bin/python -m flask --app wsgi:app run --debug --port 5000
```

生产同款启动方式：

```bash
.venv/Scripts/python.exe -m waitress --listen=127.0.0.1:5000 wsgi:app
```

开发期需要验证异步任务时可启动 Redis 后运行：

```bash
celery -A app.celery_app:celery worker --loglevel=INFO --concurrency=1
celery -A app.celery_app:celery beat --loglevel=INFO --schedule=instance/celerybeat-schedule
```

### 调试入口与常用命令

- 接口文档：`http://127.0.0.1:5000/api/docs`
- OpenAPI JSON：`http://127.0.0.1:5000/api/openapi.json`
- 健康检查：`http://127.0.0.1:5000/api/v1/health`
- 图片访问：本地可运行 `cd caddy && ./caddy.exe run --config Caddyfile.dev`，使用 `:8081` 提供图片与缩略图；在管理后台「设定 → 图床」将图床基础 URL 设为 `http://localhost:8081`。

```bash
# 导出 OpenAPI 契约（接口变更后必须执行，随后在前后台执行 npm run api:gen）
python scripts/export_openapi.py

# 运行测试
python -m pytest -q
```

## 开发须知与注意事项

- **SQLite 并发**：生产保持单个 `worker` 且 `--concurrency=1`，不要水平扩容多个 API 实例同时写同一 SQLite 文件。
- **接口契约**：修改接口或 schema 后先执行 `scripts/export_openapi.py`，再同步更新 `bilin-frontend/app/lib/schema.d.ts` 与 `bilin-admin/src/api/schema.d.ts`。
- **初始化幂等**：`init-system` 可重复执行；`OWNER_PASSWORD` 只影响首次创建的主人账号，修改 `.env` 不会重置已有密码。
- **Cookie 与跨域**：生产必须设置 `COOKIE_SECURE=true`、正确的 `FRONTEND_ORIGIN` / `ADMIN_ORIGIN` / `CORS_ORIGINS`；开发期通过 Vite 同源代理避免跨站 Cookie 问题，不要把前后台指向不同域名/IP 访问同一后端。
- **图床 CORS**：图片域名需返回 `Access-Control-Allow-Origin: *`，否则前台交互点的 alpha 透明区域命中检测会降级为矩形命中。
- **图片保护**：删除图床图片前会校验是否仍被任意卷引用，有引用返回 409；系统相册禁止删除和改名；删除相册包含卷时返回 409；删除卷仅回收不再被其他卷引用的图片。
- **图床批量替换**：只处理 `Blog.content_md` 与 `Game.review_md`，新地址固定取当前图床设置，保留旧地址后的子路径、文件名、扩展名与查询参数；先在后台预览再确认执行。
- **时区**：后台填写的随笔创建时间按浏览器本地时区提交 ISO 时间，服务端转 UTC 存储；Celery beat 时区为 `Asia/Shanghai`。
- **Docker 构建排除**：`.dockerignore` 排除了 `.env`、`.venv`、`instance/` 与测试文件，不要把本地数据打包进镜像。
- **图片目录权限**：容器写入 `/home/bilin/BilinSpace/images` 后，宿主机 Caddy 进程需有读取权限，必要时执行 `chmod -R a+rX /home/bilin/BilinSpace/images`。
- **Redis 数据库编号**：本项目使用 Redis DB 1（`redis://redis:6379/1`），避免与同机其他项目 DB 0 冲突。

- **图片目录权限**：容器写入 `/home/bilin/BilinSpace/images` 后，宿主机 Caddy 进程需有读取权限，必要时执行 `chmod -R a+rX /home/bilin/BilinSpace/images`。

完整示例见 [.env.example](.env.example)，常用项：

| 变量 | 说明 |
| --- | --- |
| `SECRET_KEY` / `ADMIN_SECRET_KEY` | 前台 / 后台会话签名密钥 |
| `APP_VERSION` | API 发布版本，独立于前后台 `package.json` 版本；通过 `/api/v1/site/config` 的 `api_version` 与 `/api/v1/health` 的 `version` 暴露 |
| `DATABASE_URL` | SQLite 地址；非 Docker 示例为 `sqlite:////home/bilin/BilinSpace/database/bilin.db`，留空时默认 `instance/bilin.db` |
| `IMAGE_ROOT` / `IMAGE_BASE_URL` | 图片磁盘目录与公网图床域名 |
| `CORS_ORIGINS` / `FRONTEND_ORIGIN` / `ADMIN_ORIGIN` / `COOKIE_SECURE` | 跨域与 Cookie 配置 |
| `DATABASE_URL` | SQLite 地址；非 Docker 示例为 `sqlite:////home/bilin/BilinSpace/database/bilin.db`，留空时默认 `instance/bilin.db` |
| `REDIS_URL` / `CELERY_BROKER_URL` / `CELERY_TASK_ALWAYS_EAGER` | Celery 与限流存储 |
| `MAP_PROVIDER` / `MAP_KEY` / `REGION_LOOKUP_*` | 地图与评论归属地（后台设定优先） |
| `IMAGE_MAX_PIXEL_COUNT` / `MAX_CONTENT_LENGTH` | 图片与请求体大小限制 |
| `LOGIN_MAX_FAILS` / `LOGIN_LOCK_MINUTES` / `ADMIN_LOGIN_RATE_LIMIT` | 登录保护 |
| `BACKUP_DIR` / `BACKUP_KEEP` / `LOG_DIR` / `LOG_LEVEL` | 备份与日志 |
