# ClipDrop

手机优先的 TikTok 视频解析与下载 PWA。粘贴公开视频链接 → 解析 → 下载平台当前可提供的最高画质版本。免安装、免注册、可添加到手机主屏幕。

**线上地址：<https://clipdrop-ew4t.onrender.com>**（Render 免费层，15 分钟无请求会休眠，冷启动约 30–60 秒）

- 前端：React + TypeScript + Vite + Tailwind CSS + Lucide，手写 Service Worker
- 后端：Python 3.12 + FastAPI + Pydantic + yt-dlp + FFmpeg
- 部署：单镜像同源（前端构建产物由后端托管），Docker + Render

> 请仅下载你拥有或获准保存的内容。ClipDrop 只解析公开可访问的视频，不使用登录凭据，不绕过私密内容、登录验证、DRM 或任何访问控制，也不承诺无水印。

## 功能（V1.0）

| 能力 | 说明 |
|---|---|
| 链接输入 | 手动输入、长按粘贴、剪贴板按钮、清空；仅接受 5 个 TikTok 主机 |
| 短链 | `vm` / `vt` / `www.tiktok.com/t/` 由后端受控解析，逐跳校验 |
| 解析 | 标题、封面、时长、分辨率、编码、音频状态、水印状态 |
| 画质 | 最高分辨率优先，同分辨率优先免封装；只做无损封装，不重编码 |
| 下载 | 有界任务队列、进度、取消、超时、大小与时长上限、临时文件自动清理 |
| 安全 | 精确主机白名单、SSRF 地址策略、yt-dlp 出站请求守卫、每 IP 限流与并发上限 |
| PWA | manifest + Service Worker（只缓存静态外壳）、可添加到主屏幕 |

## 本地运行

要求：Python 3.12+、Node 20+（仅构建前端时需要）、FFmpeg（合并分离音视频流时需要）。

```bash
# 1. 后端依赖
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
pip install -r backend/requirements.txt
pip install pytest pytest-asyncio  # 仅测试需要

# 2. 前端构建（后端托管 frontend/dist）
cd frontend
npm ci
npm run build
cd ..

# 3. 启动（务必带 --no-proxy-headers，理由见 DEPLOY.md）
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

打开 <http://127.0.0.1:8000>。

> 本机没有 FFmpeg 时，解析与下载单流视频仍然可用；需要合并分离音视频流的任务会回退到最佳带音轨流并如实标注。任务结果里的 `file.width/height/vcodec/acodec` 取自下载后的 ffprobe 实测值，缺少 ffprobe 时为 `null`，不会回填计划值。

## Docker 运行

构建上下文是仓库根目录：

```bash
docker build -t clipdrop:local -f backend/Dockerfile .
docker run --rm -p 8000:8000 --env-file .env clipdrop:local
```

或使用 compose（`.env` 可选，缺省时使用 compose 内置默认值）：

```bash
cp .env.example .env
docker compose up --build
```

## 测试

```bash
cd backend && python -m pytest tests -q
cd frontend && npm run build
```

实际执行的命令与结果见 [TEST_REPORT.md](TEST_REPORT.md)。

## 目录结构

```
frontend/   React + TS + Vite + Tailwind，public/ 含 manifest、sw.js、图标、隐私与条款页
backend/    app/{api,models,security,services,tasks}、tests、requirements.txt、Dockerfile
docker-compose.yml  render.yaml  .env.example  .dockerignore
README.md  DEPLOY.md  API.md  TEST_REPORT.md
```

## 环境变量

全部通过环境变量覆盖，完整清单与默认值见 [.env.example](.env.example)。关键项：

| 变量 | 默认 | 作用 |
|---|---|---|
| `RATE_LIMIT_PER_MINUTE` | 8 | 每 IP 每分钟解析次数上限，超出返回 429 |
| `MAX_CONCURRENT_DOWNLOADS` | 2 | 每 IP 并发下载任务上限，超出返回 429 |
| `DOWNLOAD_TIMEOUT_SECONDS` | 180 | 单任务（下载 + 封装）总超时 |
| `MAX_FILE_SIZE_MB` | 300 | 单文件大小上限 |
| `MAX_DURATION_SECONDS` | 600 | 视频时长上限 |
| `TASK_TTL_SECONDS` | 1800 | 任务完成后保留时间 |
| `TEMP_DISK_BUDGET_MB` | 2048 | 临时目录磁盘预算 |
| `TRUSTED_PROXY_HOPS` | 0 | 可信反向代理跳数；0 表示完全忽略 `X-Forwarded-For` |
| `MEDIA_HOST_ALLOWLIST` | TikTok 与 CDN 后缀 | 下载与解析器出站主机白名单 |

## 画质与水印

- 选择顺序：最高分辨率 → 同分辨率优先带音轨（免封装）→ 源站偏好 → 码率 → 文件大小。
- 排除不可播放流（`UNPLAYABLE` / bytevc2）与 DRM 流。
- 音视频分离时用 `ffmpeg -c copy` 无损封装为 MP4；编码组合不适配 MP4 时输出 MKV，绝不修改后缀伪装格式。
- 水印状态只有两种取值：`watermarked`（平台明确标注）与 `unknown`。**永远不会输出"无水印"**。

## 已知限制

- 临时文件在响应流完整结束后立即删除，任务随即变为 `expired`；客户端中途断流不会删除，可重试。
- 状态全部在内存：进程重启后所有任务失效（返回 404），临时目录会被清空。
- yt-dlp 的提取器会随 TikTok 改版失效，升级步骤见 [DEPLOY.md](DEPLOY.md)。
- 需要 `curl_cffi` 提供 impersonation：TikTok 会重置非浏览器 TLS 指纹的连接，缺少该依赖时解析会全部失败（已在 requirements 中锁定）。

## 文档

- [DEPLOY.md](DEPLOY.md)：GitHub + Render 部署、反向代理与客户端 IP、部署后验收
- [API.md](API.md)：`/api/v1` 接口合同与错误码
- [TEST_REPORT.md](TEST_REPORT.md)：实际执行的命令、结果与未验证项
