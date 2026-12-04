/**
 * V1.0 全部用户可见文案的唯一真源（仅中文）。
 * 静态文件（index.html 的 noscript、public/privacy.html、public/terms.html、
 * manifest.webmanifest）无法引用本模块，其文案与此处保持一致。
 */

export type StateKey =
  | 'emptyInput'
  | 'invalidLink'
  | 'parsing'
  | 'videoInaccessible'
  | 'videoDeleted'
  | 'privateContent'
  | 'networkError'
  | 'serverBusy'
  | 'taskTimeout'
  | 'downloadReady'
  | 'taskExpired'
  | 'offline';

/** 规格 §13 的状态文案 */
export const states: Record<StateKey, string> = {
  emptyInput: '请先粘贴 TikTok 视频链接',
  invalidLink: '请输入有效的 TikTok 链接',
  parsing: '正在解析视频，请稍候',
  videoInaccessible: '当前视频无法获取',
  videoDeleted: '该视频可能已被删除',
  privateContent: '当前内容无法公开访问',
  networkError: '网络连接失败，请重试',
  serverBusy: '当前请求较多，请稍后重试',
  taskTimeout: '下载超时，请重新尝试',
  downloadReady: '视频已准备好下载',
  taskExpired: '下载任务已过期，请重新解析',
  offline: '当前没有网络连接，请联网后重试。',
};

/** 后端错误码 → 规格状态；未列出的错误码回退到后端 error.message */
const errorCodeStates: Record<string, StateKey> = {
  INVALID_URL: 'invalidLink',
  UNSUPPORTED_HOST: 'invalidLink',
  VIDEO_NOT_FOUND: 'videoDeleted',
  PARSE_FAILED: 'videoInaccessible',
  IP_BLOCKED: 'videoInaccessible',
  PRIVATE_VIDEO: 'privateContent',
  NETWORK_ERROR: 'networkError',
  RATE_LIMITED: 'serverBusy',
  CONCURRENCY_LIMIT: 'serverBusy',
  SERVER_BUSY: 'serverBusy',
  DOWNLOAD_TIMEOUT: 'taskTimeout',
  TASK_NOT_FOUND: 'taskExpired',
  TASK_EXPIRED: 'taskExpired',
  DOWNLOAD_NOT_FOUND: 'taskExpired',
};

export function stateForErrorCode(code: string | null | undefined): StateKey | null {
  if (!code) return null;
  return errorCodeStates[code] ?? null;
}

export function messageForError(code: string | null | undefined, backendMessage?: string | null): string {
  const state = stateForErrorCode(code);
  if (state) return states[state];
  const fallback = backendMessage?.trim();
  return fallback ? fallback : copy.requestFailed;
}

export const copy = {
  brand: {
    name: 'ClipDrop',
    tag: 'Personal Utility',
  },
  hero: {
    title: '保存你喜欢的 TikTok 视频。',
    subtitle: '粘贴视频链接，获取可用的最高画质版本。',
  },
  input: {
    label: 'TikTok 视频链接',
    placeholder: '粘贴 TikTok 视频链接……',
    paste: '粘贴',
    clear: '清空输入',
    submit: '解析视频 →',
    clipboardDenied: '无法读取剪贴板，请长按输入框手动粘贴。',
  },
  actions: {
    retry: '重试',
    reparse: '重新解析',
    cancel: '取消下载',
    download: '下载视频 ↓',
  },
  video: {
    cardLabel: '视频信息',
    coverAlt: '视频封面',
    coverUnavailable: '封面不可用',
    untitled: '未命名视频',
    unknown: '未知',
    duration: '时长',
    resolution: '分辨率',
    format: '格式',
    audio: '音频',
    quality: '实际画质',
    audioPresent: '含音轨',
    audioMissing: '无音轨',
    audioMerge: '含音轨（需与视频流合并）',
    watermarkUnknown: '水印状态未知',
    watermarkPresent: '含水印',
  },
  download: {
    preparing: '正在准备下载文件，请稍候',
    progressLabel: '下载进度',
    cancelled: '已取消下载，可重新开始。',
    saved: '视频已开始下载。如需再次保存，请重新解析。',
  },
  steps: {
    title: '使用步骤',
    items: [
      { no: '01', text: '复制视频链接' },
      { no: '02', text: '粘贴并解析' },
      { no: '03', text: '下载保存视频' },
    ],
  },
  footer: {
    line: 'ClipDrop · Personal Utility',
    notice: '请仅下载你拥有或获准保存的内容。',
    privacy: '隐私政策',
    terms: '使用条款',
  },
  requestFailed: '请求失败，请稍后重试',
} as const;
