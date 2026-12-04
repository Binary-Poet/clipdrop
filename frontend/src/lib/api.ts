import type {
  CancelDownloadResponse,
  CreateDownloadResponse,
  DownloadTaskResponse,
  InspectResponse,
} from '../types';

const API_BASE = '/api/v1';
const INSPECT_TIMEOUT_MS = 45_000;
const REQUEST_TIMEOUT_MS = 20_000;

export type ApiErrorKind = 'api' | 'network' | 'timeout' | 'malformed';

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly kind: ApiErrorKind;

  constructor(code: string, message: string, status: number, kind: ApiErrorKind) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.kind = kind;
  }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError('NETWORK_ERROR', '', 0, 'network');
}

function readErrorBody(payload: unknown): { code: string; message: string } | null {
  if (!payload || typeof payload !== 'object') return null;
  const error = (payload as { error?: unknown }).error;
  if (!error || typeof error !== 'object') return null;
  const { code, message } = error as { code?: unknown; message?: unknown };
  if (typeof code !== 'string' || code.length === 0) return null;
  return { code, message: typeof message === 'string' ? message : '' };
}

async function requestJson<T>(path: string, init: RequestInit, timeoutMs: number): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        ...init,
        cache: 'no-store',
        signal: controller.signal,
        headers: {
          Accept: 'application/json',
          ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        },
      });
    } catch {
      throw new ApiError('NETWORK_ERROR', '', 0, controller.signal.aborted ? 'timeout' : 'network');
    }

    const text = await response.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = null;
      }
    }

    if (!response.ok) {
      const body = readErrorBody(payload);
      if (body) throw new ApiError(body.code, body.message, response.status, 'api');
      throw new ApiError('UNKNOWN', '', response.status, 'malformed');
    }
    if (!payload || typeof payload !== 'object') {
      throw new ApiError('UNKNOWN', '', response.status, 'malformed');
    }
    // 仅在 success === false 时视为错误体：失败任务的 200 响应本身带有 error 字段
    const isFailure = (payload as { success?: unknown }).success === false;
    const failure = isFailure ? readErrorBody(payload) : null;
    if (failure) throw new ApiError(failure.code, failure.message, response.status, 'api');
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError('NETWORK_ERROR', '', 0, controller.signal.aborted ? 'timeout' : 'network');
  } finally {
    clearTimeout(timer);
  }
}

function malformed(status: number): ApiError {
  return new ApiError('UNKNOWN', '', status, 'malformed');
}

export async function inspectVideo(url: string): Promise<InspectResponse> {
  const payload = await requestJson<InspectResponse>(
    '/videos/inspect',
    { method: 'POST', body: JSON.stringify({ url }) },
    INSPECT_TIMEOUT_MS,
  );
  if (!payload.video || typeof payload.download_id !== 'string' || payload.download_id.length === 0) {
    throw malformed(200);
  }
  return payload;
}

export async function createDownload(downloadId: string): Promise<CreateDownloadResponse> {
  const payload = await requestJson<CreateDownloadResponse>(
    '/downloads',
    { method: 'POST', body: JSON.stringify({ download_id: downloadId }) },
    REQUEST_TIMEOUT_MS,
  );
  if (typeof payload.task_id !== 'string' || payload.task_id.length === 0) throw malformed(200);
  return payload;
}

export async function getDownloadTask(taskId: string): Promise<DownloadTaskResponse> {
  const payload = await requestJson<DownloadTaskResponse>(
    `/downloads/${encodeURIComponent(taskId)}`,
    { method: 'GET' },
    REQUEST_TIMEOUT_MS,
  );
  if (typeof payload.task_id !== 'string' || typeof payload.status !== 'string') throw malformed(200);
  return payload;
}

export async function cancelDownload(taskId: string): Promise<CancelDownloadResponse> {
  return requestJson<CancelDownloadResponse>(
    `/downloads/${encodeURIComponent(taskId)}/cancel`,
    { method: 'POST' },
    REQUEST_TIMEOUT_MS,
  );
}
