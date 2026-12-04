# API 文档（`/api/v1`）

所有响应为 JSON（文件下载接口除外）。错误体统一为：

```json
{ "success": false, "error": { "code": "<CODE>", "message": "<中文可读提示>" } }
```

服务端日志只记录错误码、异常类型与去掉 query 的 URL；traceback 不会返回给客户端。

## 1. 解析视频

`POST /api/v1/videos/inspect`

请求：

```json
{ "url": "https://www.tiktok.com/@tiktok/video/7714103616696667423" }
```

成功（200）：

```json
{
  "success": true,
  "video": {
    "title": "…",
    "thumbnail": "https://p16-common-sign.tiktokcdn-us.com/…",
    "duration": 39.0,
    "width": 1080,
    "height": 1920,
    "format": "mp4",
    "watermark_status": "unknown",
    "vcodec": "h265",
    "acodec": "aac",
    "has_audio": true,
    "needs_merge": false,
    "filesize": 7911773
  },
  "download_available": true,
  "download_id": "RnR2Y9wtY4_AkfQXJ1r4OCtSwuhAokqkxQsL6SQfv9c"
}
```

- `watermark_status` 只会是 `unknown` 或 `watermarked`，**不会**出现"无水印"。
- `format` 是计划下载的容器；任务完成后的真实容器见下载状态接口的 `file.ext`。
- `download_id` 为 32 字节随机令牌，默认有效期 600 秒（`INSPECT_TTL_SECONDS`）。
- 支持的主机（精确匹配）：`tiktok.com`、`www.tiktok.com`、`m.tiktok.com`、`vm.tiktok.com`、`vt.tiktok.com`。裸域与 `m.` 会规范化为 `www.tiktok.com`；短链由后端受控解析（最多 5 跳、逐跳校验）。

## 2. 创建下载任务

`POST /api/v1/downloads`

请求：`{ "download_id": "<inspect 返回的 download_id>" }`

成功（200）：`{ "success": true, "task_id": "<32 位十六进制>", "status": "queued" }`

## 3. 查询任务状态

`GET /api/v1/downloads/{task_id}`

成功（200）：

```json
{
  "task_id": "5d1490cd81855b8163ae937935517d5b",
  "status": "completed",
  "progress": 100,
  "download_url": "/api/v1/downloads/5d1490cd81855b8163ae937935517d5b/file",
  "error": null,
  "file": {
    "filename": "clipdrop-7714103616696667423-1920p.mp4",
    "ext": "mp4",
    "size_bytes": 7911773,
    "width": 1080,
    "height": 1920,
    "vcodec": "h264",
    "acodec": "aac",
    "watermark_status": "unknown"
  }
}
```

- `status`：`queued` | `processing` | `completed` | `failed` | `expired`
- `progress`：0–100
- `file` 的 `width/height/vcodec/acodec` 取自下载后的 ffprobe 实测值；环境缺少 ffprobe 时为 `null`。
- 取消的任务是 `failed` 且 `error.code = "CANCELLED"`。

## 4. 下载文件

`GET /api/v1/downloads/{task_id}/file`

- 200：流式响应
  - `Content-Type`：`video/mp4` | `video/x-matroska` | `video/webm` | `video/quicktime`
  - `Content-Disposition: attachment; filename="clipdrop-<video_id>-<height>p.<ext>"`
  - `Content-Length`、`Cache-Control: no-store`
- 响应流**完整结束**后文件被删除、任务置为 `expired`；客户端中途断流不删除，可重试。

## 5. 取消任务

`POST /api/v1/downloads/{task_id}/cancel`

成功（200）：`{ "success": true, "task_id": "…", "status": "…" }`

## 6. 健康检查

`GET /api/v1/health` → 200 `{"status": "ok", "version": "1.0.0"}`

## 错误码

| 错误码 | HTTP | 含义 |
|---|---|---|
| `INVALID_URL` | 400 | 链接格式不正确、非 http(s)、含用户信息、路径不是视频地址 |
| `UNSUPPORTED_HOST` | 400 | 主机不在白名单，或端口非默认 |
| `VIDEO_NOT_FOUND` | 404 | 视频不存在或已删除 |
| `PRIVATE_VIDEO` | 403 | 私密内容，需要登录才能访问（不会尝试登录） |
| `IP_BLOCKED` | 403 | 当前出口 IP 被平台限制 |
| `PARSE_FAILED` | 422 | 解析失败、短链跳转异常、视频时长超限 |
| `NETWORK_ERROR` | 502 | 网络失败或目标地址被安全策略拒绝 |
| `RATE_LIMITED` | 429 | 超出每 IP 每分钟解析次数 |
| `CONCURRENCY_LIMIT` | 429 | 超出每 IP 并发下载任务数 |
| `SERVER_BUSY` | 503 | 队列已满或临时磁盘预算不足 |
| `DOWNLOAD_NOT_FOUND` | 404 | `download_id` 不存在或已过期 |
| `TASK_NOT_FOUND` | 404 | 任务不存在（含进程重启后） |
| `TASK_EXPIRED` | 410 | 任务已过期，文件已清理 |
| `TASK_NOT_READY` | 409 | 任务尚未完成 |
| `TASK_NOT_CANCELLABLE` | 409 | 任务已结束，无法取消 |
| `DOWNLOAD_TIMEOUT` | 504 | 下载或封装超时 |
| `FILE_TOO_LARGE` | 413 | 超过 `MAX_FILE_SIZE_MB` |
| `DOWNLOAD_FAILED` | 502 | 下载失败（含上游 403、容器无法识别） |
| `CANCELLED` | 409 | 任务已取消 |
| `INTERNAL_ERROR` | 500 | 服务器内部错误 |

## 限流与配额

- 解析：每 IP 每分钟 `RATE_LIMIT_PER_MINUTE`（默认 8）次。
- 下载：每 IP 同时最多 `MAX_CONCURRENT_DOWNLOADS`（默认 2）个任务；全局队列长度 `QUEUE_MAXSIZE`（默认 32）。
- 单任务超时 `DOWNLOAD_TIMEOUT_SECONDS`（默认 180 秒），单文件上限 `MAX_FILE_SIZE_MB`（默认 300MB），时长上限 `MAX_DURATION_SECONDS`（默认 600 秒）。
- 客户端 IP 默认取 socket 对端；仅当 `TRUSTED_PROXY_HOPS > 0` 时才解析 `X-Forwarded-For`。
