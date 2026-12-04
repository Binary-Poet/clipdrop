import type { StateKey } from './copy';

const TIKTOK_HOSTS = new Set([
  'tiktok.com',
  'www.tiktok.com',
  'm.tiktok.com',
  'vm.tiktok.com',
  'vt.tiktok.com',
]);

export type UrlCheck = { ok: true; url: string } | { ok: false; reason: Extract<StateKey, 'emptyInput' | 'invalidLink'> };

/**
 * 仅做本地可判定的校验：非空、可解析、http(s)、主机属于 TikTok 精确白名单。
 * 路径形态由后端判定（INVALID_URL / UNSUPPORTED_HOST），前端不重复实现。
 */
export function validateTikTokUrl(raw: string): UrlCheck {
  const value = raw.trim();
  if (value.length === 0) return { ok: false, reason: 'emptyInput' };

  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    return { ok: false, reason: 'invalidLink' };
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return { ok: false, reason: 'invalidLink' };
  }
  const host = parsed.hostname.toLowerCase().replace(/\.$/, '');
  if (!TIKTOK_HOSTS.has(host)) return { ok: false, reason: 'invalidLink' };

  return { ok: true, url: value };
}
