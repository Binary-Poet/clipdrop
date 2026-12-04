import { useState, type ReactNode } from 'react';
import { HelpCircle, ImageOff, Stamp } from 'lucide-react';
import { copy } from '../lib/copy';
import { formatDuration, formatResolution, qualityLabel } from '../lib/format';
import type { TaskFile, VideoInfo } from '../types';

interface VideoCardProps {
  video: VideoInfo;
  file: TaskFile | null;
  children: ReactNode;
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 break-words text-sm text-body">{value}</dd>
    </div>
  );
}

export function VideoCard({ video, file, children }: VideoCardProps) {
  const [coverFailed, setCoverFailed] = useState(false);

  // 任务完成后以后端 ffprobe 的真实值为准，否则使用 inspect 返回的计划值
  const width = file?.width ?? video.width;
  const height = file?.height ?? video.height;
  const vcodec = file?.vcodec ?? video.vcodec;
  const acodec = file?.acodec ?? video.acodec;
  const watermark = file?.watermark_status ?? video.watermark_status;
  const hasAudio = acodec ? acodec.toLowerCase() !== 'none' : video.has_audio;

  const rawFormat = (file?.ext ?? video.format)?.trim();
  const format = rawFormat ? rawFormat.toUpperCase() : copy.video.unknown;
  const duration = formatDuration(video.duration);
  const resolution = formatResolution(width, height);
  const quality = qualityLabel(width, height, vcodec, acodec);
  const title = video.title?.trim() ? video.title.trim() : copy.video.untitled;
  const audioText = hasAudio
    ? video.needs_merge
      ? copy.video.audioMerge
      : copy.video.audioPresent
    : copy.video.audioMissing;
  const watermarked = watermark === 'watermarked';
  const showCover = Boolean(video.thumbnail) && !coverFailed;

  return (
    <section
      aria-label={copy.video.cardLabel}
      className="mt-4 rounded-card border border-divider bg-card p-4 sm:p-5"
    >
      <div className="flex items-center justify-center overflow-hidden rounded-button border border-divider bg-page">
        {showCover ? (
          <img
            src={video.thumbnail ?? undefined}
            alt={copy.video.coverAlt}
            referrerPolicy="no-referrer"
            loading="lazy"
            decoding="async"
            onError={() => setCoverFailed(true)}
            className="h-auto max-h-[420px] w-full object-contain"
          />
        ) : (
          <div className="flex h-40 w-full flex-col items-center justify-center gap-2 text-muted">
            <ImageOff className="h-6 w-6" aria-hidden="true" />
            <span className="text-xs">{copy.video.coverUnavailable}</span>
          </div>
        )}
      </div>

      <h2 className="mt-4 min-w-0 break-words text-base font-semibold leading-snug text-body">{title}</h2>

      <div className="mt-2">
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${
            watermarked ? 'border-danger/40 text-danger' : 'border-divider text-muted'
          }`}
        >
          {watermarked ? (
            <Stamp className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {watermarked ? copy.video.watermarkPresent : copy.video.watermarkUnknown}
        </span>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-divider pt-4">
        <Row label={copy.video.duration} value={duration ?? copy.video.unknown} />
        <Row label={copy.video.resolution} value={resolution ?? copy.video.unknown} />
        <Row label={copy.video.format} value={format} />
        <Row label={copy.video.audio} value={audioText} />
        <div className="col-span-2 min-w-0">
          <Row label={copy.video.quality} value={quality ?? copy.video.unknown} />
        </div>
      </dl>

      <div className="mt-4 border-t border-divider pt-4">{children}</div>

      <p className="mt-3 text-xs leading-relaxed text-muted">{copy.footer.notice}</p>
    </section>
  );
}
