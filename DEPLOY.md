# 部署说明（GitHub + Docker + Render）

**当前状态：已部署上线** —— <https://clipdrop-ew4t.onrender.com>（Render 免费层，新加坡区域，服务 ID `srv-dc9am9l9el5s73b5l43g`）。验收结果见 [TEST_REPORT.md](TEST_REPORT.md) 第 9 节。

本文档同时说明如何从零复现部署、如何调整配置，以及何时需要额外授权。

## 1. 前置条件

- GitHub 仓库（本仓库根目录即项目根，已包含 `render.yaml`）
- Render 账号
- 本地已验证通过（见 [TEST_REPORT.md](TEST_REPORT.md)）

## 2. 推送到 GitHub

仓库已初始化但未提交任何内容。请自行检查并提交：

```bash
git status --short
git add .gitignore .dockerignore .env.example docker-compose.yml render.yaml README.md DEPLOY.md API.md TEST_REPORT.md backend frontend
git commit -m "ClipDrop V1.0"
git remote add origin <你的仓库地址>
git push -u origin main
```

不要提交 `.env`、`.venv`、`node_modules`、`frontend/dist`、`backend/.tmp`（已在 `.gitignore` 中）。

## 3. Render 部署

1. Render → **New +** → **Blueprint**，选择该仓库（会自动读取 `render.yaml`）。
2. 服务类型为 Docker Web Service，`dockerfilePath: backend/Dockerfile`，`dockerContext: .`（构建上下文必须是仓库根）。
3. 计划：**Starter 或更高**。免费计划会休眠，且临时文件与出站 IP 稳定性都不适合下载服务。
4. 健康检查路径：`/api/v1/health`。
5. Render 自动提供 HTTPS 证书。

### 环境变量

`render.yaml` 已内置全部必需变量与默认值，可按需在 Render 控制台覆盖。关键项：

| 变量 | 建议值 | 说明 |
|---|---|---|
| `TRUSTED_PROXY_HOPS` | `1` | Render 边缘代理会覆写 `X-Forwarded-For`，确认后再设为 1 |
| `RATE_LIMIT_PER_MINUTE` | `8` | 公网建议先保守 |
| `MAX_CONCURRENT_DOWNLOADS` | `2` | 受实例带宽与磁盘限制 |
| `MAX_FILE_SIZE_MB` | `300` | 超出返回 413 |
| `TEMP_DISK_BUDGET_MB` | `2048` | 临时目录预算，超出时淘汰最旧任务 |

## 4. 反向代理与客户端 IP（重要）

后端**必须**以 `--no-proxy-headers` 运行（Dockerfile 的 `CMD` 已包含）。原因：uvicorn 默认开启代理头中间件，会在应用之前用 `X-Forwarded-For` 改写 `scope["client"]`，攻击者只需加一个头就能绕过每 IP 限流与并发限制。

客户端地址由 `backend/app/security/client_ip.py` 决定：

- `TRUSTED_PROXY_HOPS=0`（默认）：完全忽略 `X-Forwarded-For`，只信任 socket 对端地址。
- `TRUSTED_PROXY_HOPS=1`：取 `X-Forwarded-For` 中从右数第 1 项。

如果你在 Render 之外自建 nginx/Cloudflare，请按实际代理层数设置，并确保代理会**覆写**（而不是追加）客户端可控的 `X-Forwarded-For`。

## 5. 部署后验收

```bash
BASE=https://<你的域名>

curl -s $BASE/api/v1/health
# 期望 {"status":"ok","version":"1.0.0"}

curl -s -X POST $BASE/api/v1/videos/inspect \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://www.tiktok.com/@tiktok/video/<真实公开视频ID>"}'
# 期望 success:true，且 video.watermark_status 为 unknown 或 watermarked

# 恶意输入应全部 400
for u in 'file:///etc/passwd' 'http://169.254.169.254/' 'https://tiktok.com.evil.com/x'; do
  curl -s -o /dev/null -w "%{http_code} $u\n" -X POST $BASE/api/v1/videos/inspect \
    -H 'Content-Type: application/json' -d "{\"url\":\"$u\"}"
done

# 限流：连续 9 次解析，第 9 次应为 429
```

然后在手机上打开站点：

1. Android Chrome → 菜单 → 添加到主屏幕；iOS Safari → 分享 → 添加到主屏幕。
2. 粘贴一条真实公开链接 → 解析 → 下载，确认文件可完整播放。
3. 飞行模式下打开，确认显示"当前没有网络连接，请联网后重试。"。

## 6. 成本与容量

带宽、磁盘与流量费用取决于托管平台当时的实际价格，请以 Render 官方定价为准。下载服务是出站带宽密集型，建议：

- 先用小 `MAX_FILE_SIZE_MB` 与小并发上线，观察带宽与成本。
- 需要多实例时，限流与任务状态必须迁移到 Redis 或平台级 WAF（当前实现是单进程内存状态，多实例会各自计数）。

## 7. 排障

| 现象 | 原因与处理 |
|---|---|
| 解析全部 `NETWORK_ERROR` | 缺少 `curl_cffi`（impersonation）或 TikTok 拒绝当前出口 IP；确认镜像已安装依赖 |
| 下载 `DOWNLOAD_FAILED`（上游 403） | 媒体 CDN 拒绝：确认解析与下载在同一进程内完成（会话 Cookie 由解析产生），并检查 `MEDIA_HOST_ALLOWLIST` 是否覆盖实际 CDN 主机 |
| 解析 `PARSE_FAILED` | yt-dlp 提取器过期：按 `backend/requirements.txt` 顶部注释升级并重跑测试 |
| 需要合并音视频时失败 | 镜像缺少 ffmpeg：`backend/Dockerfile` 已 `apt-get install ffmpeg`，自定义镜像请保留 |
| 限流看起来失效 | 确认以 `--no-proxy-headers` 启动，且 `TRUSTED_PROXY_HOPS` 与实际代理层数一致 |
