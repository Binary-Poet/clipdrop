# 测试报告（ClipDrop V1.0）

本报告只记录**实际执行过**的命令与结果。未执行或被环境阻塞的项目单列在第 6 节，不以模拟结果替代。

## 1. 环境

| 项 | 版本 |
|---|---|
| OS | Windows 10 Home China，PowerShell 5 |
| Python | 3.12.0（`.venv`） |
| 后端依赖 | fastapi 0.165.1、uvicorn 0.55.0、pydantic 2.14.4、pydantic-settings 2.16.4、httpx 0.29.0、yt-dlp 2026.11.23、curl_cffi 0.17.0 |
| 测试依赖 | pytest 9.2.0、pytest-asyncio 1.5.0 |
| Node / npm | v24.14.1 / 11.11.0 |
| Docker CLI | 29.5.2（**守护进程不可用**，见第 6 节） |
| FFmpeg / ffprobe | **宿主机未安装** |

## 2. 自动化测试

| 命令 | 结果 |
|---|---|
| `cd backend && python -m pytest tests -q` | **170 passed**，1 warning（starlette TestClient 对 httpx 的库级弃用提示），exit 0 |
| `cd frontend && npm run build`（`tsc --noEmit && vite build`） | exit 0，产物 `dist/assets/index-DbEDyN5H.js`（248.6 kB，gzip 78.9 kB）、`index-MJDwGP3N.css`（13.7 kB） |

测试覆盖：URL 规范化与精确主机白名单、SSRF 地址策略（loopback/私网/link-local/CGNAT/多播/保留/元数据/NAT64/IPv4-mapped）、格式选择（UNPLAYABLE 排除、水印判定、分辨率优先、合并决策、容器嗅探）、错误码映射、任务 TTL/磁盘预算/每 IP 并发、请求守卫与 Cookie 域过滤、日志脱敏、部署配置守卫、API 层校验。

## 3. 真实端到端验收（真实公开视频，无假数据）

被测链接：`https://www.tiktok.com/@tiktok/video/7714103616696667423`（@tiktok 官方账号公开视频）。
服务：`uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-proxy-headers`。

| 检查 | 结果 |
|---|---|
| `GET /api/v1/health` | 200，body 精确为 `{"status":"ok","version":"1.0.0"}` |
| `POST /api/v1/videos/inspect` | 200，`success:true`，1080×1920、`mp4`、`h265`+`aac`、`has_audio:true`、`needs_merge:false`、`filesize:7911773` |
| 封面 | `thumbnail` 非空（`p16-common-sign.tiktokcdn-us.com`） |
| 水印状态 | `unknown`（如实，未出现"无水印"） |
| `POST /api/v1/downloads` | 200，返回 `task_id`，状态 `queued` |
| 轮询至终态 | `completed`，`progress:100`，`download_url` 存在，`file.size_bytes:7911773` |
| `GET …/file` | 200，`Content-Type: video/mp4`，`Content-Disposition: attachment; filename="clipdrop-7714103616696667423-1920p.mp4"`，`Content-Length: 7911773`，`Cache-Control: no-store` |
| 字节完整性 | 实际写入 7,911,773 字节，与 `Content-Length` 及 `file.size_bytes` 一致 |
| 容器真实性 | 魔数 `00 00 00 1c ftypisom`（真实 MP4，未改后缀） |
| 传输完成后 | 任务变为 `expired`，`file` 与 `download_url` 置空 |
| 二次请求文件 | 410 `TASK_EXPIRED` |
| 未知任务 | 404 `TASK_NOT_FOUND` |

> `file.width/height/vcodec/acodec` 在本机为 `null`：宿主机无 ffprobe，后端只报实测值、不回填计划值。容器内（已装 ffmpeg）应返回实测值，此项未验证，见第 6 节。

## 4. 安全验收（20 项全部通过）

| 类别 | 用例 | 结果 |
|---|---|---|
| URL/SSRF | `file:///etc/passwd` | 400 `INVALID_URL` |
| | `http://169.254.169.254/latest/meta-data/` | 400 `UNSUPPORTED_HOST` |
| | `https://tiktok.com.evil.com/x` | 400 `UNSUPPORTED_HOST` |
| | `http://127.0.0.1:8010/api/v1/health` | 400 `UNSUPPORTED_HOST` |
| | `http://[::1]/` | 400 `UNSUPPORTED_HOST` |
| | `https://www.tiktok.com/explore` | 400 `INVALID_URL` |
| | `https://www.tiktok.com:8443/@a/video/1` | 400 `UNSUPPORTED_HOST` |
| | `https://user:pass@www.tiktok.com/@a/video/1` | 400 `INVALID_URL` |
| 请求体 | `{"url":123}` | 400 `INVALID_URL` |
| | 非法 JSON | 400 |
| | `GET` 打到 POST-only 路径 | 404 + 统一错误体 |
| IP 欺骗 | 限流窗口已满后，携带 6 个不同 `X-Forwarded-For` | **全部 429 `RATE_LIMITED`**（头部被忽略） |
| 任务/路径 | `/api/v1/downloads/../../etc/passwd` 等 3 种穿越写法 | 404，未越权 |
| | 未知 `task_id` 取文件 | 404 `TASK_NOT_FOUND` |
| | `download_id` 为 `../../etc/passwd` | 404 `DOWNLOAD_NOT_FOUND` |
| 静态面 | `/../app.py`、`/..%2fapp.py`、`/backend/app/config.py` | 404 |

## 5. 真实浏览器验收

工具：TRAE 内置浏览器（Chrome 内核）。**视口为 960×611**；360px 无横向溢出由首轮会话用 356px iframe 模拟验证（`scrollWidth == clientWidth == 341`，溢出元素 0 个）。

| 检查 | 结果 |
|---|---|
| 首页渲染 | 标题、输入框、`粘贴`/`解析视频 →`、三步说明、页脚合规提示均可见 |
| 无横向溢出 | `scrollWidth(945) <= innerWidth(960)` |
| 解析中状态 | 显示"正在解析视频，请稍候" |
| 结果卡片（真实视频 7710348513128828191） | 标题、封面真实加载（`naturalWidth:540`，`referrerpolicy="no-referrer"`）、`1080 × 1920`、`MP4`、`含音轨`、`1920p · HEVC · AAC` |
| 水印徽标 | "水印状态未知"；全页无"无水印"字样 |
| 下载交互 | 点击 `下载视频 ↓` → 进度 → "视频已准备好下载" → 自动触发同源下载 → 完成后显示"视频已开始下载。如需再次保存，请重新解析。" + `重新解析` |
| 空输入 | "请先粘贴 TikTok 视频链接" |
| 非法链接 | "请输入有效的 TikTok 链接"，且**旧结果卡片被清除**（不会误下旧视频） |
| PWA | `navigator.serviceWorker.controller` = `/sw.js`；缓存仅含 `clipdrop-v1-shell`（`/`、`index.html`、manifest、favicon、4 个图标、隐私/条款页）与 `clipdrop-v1-assets`（2 个哈希资源）；**未缓存任何 `/api/` 响应或视频** |
| 图标 | `icon-192.png` 192×192、`icon-512.png` 512×512、`icon-maskable-512.png` 512×512、`apple-touch-icon.png` 180×180（读取 PNG IHDR 校验） |
| 构建产物 | `dist/` 含 `index.html`、`sw.js`、`manifest.webmanifest`、`favicon.svg`、`privacy.html`、`terms.html`、`icons/`、`assets/` |

## 6. 未验证 / 被阻塞项（如实记录）

| 项目 | 状态 | 原因 |
|---|---|---|
| Docker 多阶段构建 | **已验证（远程）** | Render 使用 `backend/Dockerfile` 远程构建成功，详见第 9 节；本机 Docker 守护进程仍不可用，未在本机构建 |
| 容器内 ffprobe 实测分辨率/编码 | **已验证（远程）** | 公网服务返回 `file.width=1080, height=1920, vcodec=hevc, acodec=aac`，即下载后 ffprobe 实测值 |
| 音视频分离的 FFmpeg 无损合并 | **未执行** | 测试样本为 progressive 单流（`needs_merge:false`）；合并路径仅由单元测试覆盖命令构造与回退逻辑 |
| 真实 iPhone Safari / Android Chrome 真机 | **未执行** | 需真机；添加到主屏幕、独立窗口、iOS 下载行为均未验证 |
| 离线运行时提示 | **部分验证** | 已验证 SW 接管与缓存内容；未在断网状态下触发离线提示 |
| 短链（`vm`/`vt`/`/t/`）真实跳转 | **未执行** | 解析器由单元测试（假 transport）覆盖；未使用真实短链样本 |
| 公网部署与 HTTPS | **已完成** | <https://clipdrop-ew4t.onrender.com>，详见第 9 节 |
| 360px 真机视口 | **部分验证** | 仅 iframe 模拟；真实移动视口未验证 |
| 多实例限流一致性 | **不适用** | 限流与任务状态为单进程内存实现，多实例部署需迁移到 Redis 或平台级 WAF |

## 9. 公网部署验收（Render 免费层，新加坡）

- 地址：<https://clipdrop-ew4t.onrender.com>
- 服务 ID：`srv-dc9am9l9el5s73b5l43g`；计划 `free`；区域 `singapore`；健康检查 `/api/v1/health`
- 部署状态：`build_in_progress` → `update_in_progress` → **`live`**
- 运行时环境变量：`TRUSTED_PROXY_HOPS=1`（Render 代理会设置 `X-Forwarded-For`），其余与 `.env.example` 一致

| 检查 | 结果 |
|---|---|
| `GET /api/v1/health` | 200 `{"status":"ok","version":"1.0.0"}`，耗时 1.27s |
| 首页 | 200，2379 B |
| `POST /videos/inspect`（真实公开视频） | 200，1080×1920、mp4、h265+aac、`watermark_status:unknown`，耗时 1.98s |
| 机房 IP 是否被 TikTok 限制 | **未被限制**，解析正常（此前预判的风险未发生） |
| `POST /downloads` → 轮询 | `queued` → `completed`，`progress:100` |
| `GET …/file` | 200，`video/mp4`，`attachment; filename="clipdrop-7714103616696667423-1920p.mp4"` |
| 字节完整性 | 7,911,773 B，与 `Content-Length` 及 `file.size_bytes` 完全一致；魔数 `ftypisom` |
| 下载后 ffprobe 实测 | `width:1080, height:1920, vcodec:hevc, acodec:aac`（容器内 ffprobe 生效） |
| 传输完成后 | 任务 `expired`，文件已清理 |
| 恶意 URL（4 例） | 全部 400，错误码正确，无内部细节泄露 |
| 限流 | 连续 10 次：前 8 次通过，第 9/10 次 **429**，与 `RATE_LIMIT_PER_MINUTE=8` 一致 |
| 伪造 `X-Forwarded-For` | 3 次全部 **429**，无法绕过限流（`TRUSTED_PROXY_HOPS=1` 在 Render 单层代理下行为正确） |
| PWA 资源（HTTPS） | `manifest.webmanifest` 200、`sw.js` 200、3 个图标 200、隐私/条款页 200 |

**免费层已知限制**：15 分钟无请求休眠，冷启动约 30–60 秒；512MB 内存 / 弱 CPU，需要 FFmpeg 合并的较大视频可能超时；每月 750 小时额度。

## 7. 验证过程中发现并已修复的缺陷

1. **解析全部失败**：TikTok 会重置非浏览器 TLS 指纹的连接，yt-dlp 的 Urllib handler 全部超时/被重置。安装 `curl_cffi` 后 6/6 成功 → 已锁定进 `backend/requirements.txt`（必需依赖，非可选）。
2. **下载 403**：媒体 CDN 要求携带解析时获得的匿名会话 Cookie（`ttwid`/`tt_csrf_token`/`tt_chain_token`）+ `Referer`。原实现只带 Referer → 已捕获会话 Cookie 并按域过滤后随下载发送（附单元测试）。
3. **封面永远为空**：yt-dlp 在 `process=False` 下不派生 `thumbnail`，只有 `thumbnails` 列表 → 已按 `originCover` > `cover` > 最高 preference 派生（附 6 项单元测试）。
4. **限流可被绕过（P0）**：uvicorn 默认 `proxy_headers` 会在应用之前用 `X-Forwarded-For` 改写 `scope["client"]`，攻击者加一个头即可绕过每 IP 限流与并发限制 → 启动命令强制 `--no-proxy-headers`，并加部署配置守卫测试。
5. **日志泄露签名 URL**：httpx 在 INFO 级别打印含 `signature`、`tk=tt_chain_token` 的完整媒体 URL → 已将 `httpx`/`httpcore` 日志级别降为 WARNING（附测试）。
6. **重新部署后前端不更新**：Service Worker 导航处理会返回浏览器 HTTP 缓存中的旧 HTML → 改为 `cache: no-store` 并在成功导航后刷新 shell 缓存；实测第二次导航即加载新 bundle。
7. **陈旧可操作状态**：提交无效链接后上一个视频的结果卡片（含下载按钮）仍然保留，可能误下旧视频 → 校验失败时重置解析与下载状态；浏览器实测 `cardPresent: false`。
8. **配置不一致**：`MEDIA_HOST_ALLOWLIST` 的环境示例与代码默认值不一致（示例缺少 `*.` 通配，会拦截真实 CDN 子域）→ 已统一；并补齐 `.dockerignore`（否则 `node_modules` 会进入构建上下文）。

## 8. 复现命令

```bash
# 后端测试
cd backend && python -m pytest tests -q

# 前端构建
cd frontend && npm run build

# 本地服务（务必 --no-proxy-headers）
cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-proxy-headers

# 容器（需 Docker 守护进程）
docker build -t clipdrop:local -f backend/Dockerfile .
docker run --rm -p 8000:8000 --env-file .env clipdrop:local
docker compose config
```
