const CODEC_LABELS: Array<[RegExp, string]> = [
  [/^(avc1|avc3|h264)/i, 'H.264'],
  [/^(hev1|hvc1|h265|hevc)/i, 'HEVC'],
  [/^(vp09|vp9)/i, 'VP9'],
  [/^(av01|av1)/i, 'AV1'],
  [/^(mp4a|aac)/i, 'AAC'],
  [/^opus/i, 'Opus'],
  [/^(mp3|mpeg)/i, 'MP3'],
];

export function codecLabel(codec: string | null | undefined): string | null {
  if (!codec) return null;
  const value = codec.trim();
  if (value.length === 0 || value.toLowerCase() === 'none') return null;
  for (const [pattern, label] of CODEC_LABELS) {
    if (pattern.test(value)) return label;
  }
  return value;
}

export function formatDuration(seconds: number | null | undefined): string | null {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return null;
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = total % 60;
  const pad = (value: number) => String(value).padStart(2, '0');
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(rest)}` : `${minutes}:${pad(rest)}`;
}

export function formatResolution(width: number | null, height: number | null): string | null {
  if (!width || !height) return null;
  return `${width} × ${height}`;
}

export function qualityLabel(
  width: number | null,
  height: number | null,
  vcodec: string | null,
  acodec: string | null,
): string | null {
  const parts: string[] = [];
  if (height) parts.push(`${height}p`);
  else if (width) parts.push(`${width}px 宽`);
  const video = codecLabel(vcodec);
  if (video) parts.push(video);
  const audio = codecLabel(acodec);
  if (audio) parts.push(audio);
  return parts.length > 0 ? parts.join(' · ') : null;
}
