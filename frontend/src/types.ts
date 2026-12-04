export type WatermarkStatus = 'unknown' | 'watermarked';

export interface VideoInfo {
  title: string;
  thumbnail: string | null;
  duration: number | null;
  width: number | null;
  height: number | null;
  format: string;
  watermark_status: WatermarkStatus;
  vcodec: string | null;
  acodec: string | null;
  has_audio: boolean;
  needs_merge: boolean;
  filesize: number | null;
}

export interface InspectResponse {
  success: true;
  video: VideoInfo;
  download_available: true;
  download_id: string;
}

export interface CreateDownloadResponse {
  success: true;
  task_id: string;
  status: 'queued' | 'processing';
}

export interface CancelDownloadResponse {
  success: true;
  task_id: string;
  status: string;
}

export type TaskStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'expired';

export interface TaskError {
  code: string;
  message: string;
}

export interface TaskFile {
  filename: string;
  ext: string;
  size_bytes: number;
  width: number | null;
  height: number | null;
  vcodec: string | null;
  acodec: string | null;
  watermark_status: WatermarkStatus;
}

export interface DownloadTaskResponse {
  task_id: string;
  status: TaskStatus;
  progress: number;
  download_url: string | null;
  error: TaskError | null;
  file: TaskFile | null;
}

export interface ApiErrorResponse {
  success: false;
  error: TaskError;
}
