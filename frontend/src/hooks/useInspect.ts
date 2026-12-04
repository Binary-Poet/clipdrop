import { useCallback, useRef, useState } from 'react';
import { inspectVideo } from '../lib/api';
import { states } from '../lib/copy';
import { problemFromError, type UiProblem } from '../lib/problem';
import type { VideoInfo } from '../types';

export type InspectPhase = 'idle' | 'parsing' | 'ready' | 'error';

export interface InspectController {
  phase: InspectPhase;
  video: VideoInfo | null;
  downloadId: string | null;
  problem: UiProblem | null;
  lastUrl: string;
  inspect: (url: string) => Promise<void>;
  reset: () => void;
}

export function useInspect(): InspectController {
  const [phase, setPhase] = useState<InspectPhase>('idle');
  const [video, setVideo] = useState<VideoInfo | null>(null);
  const [downloadId, setDownloadId] = useState<string | null>(null);
  const [problem, setProblem] = useState<UiProblem | null>(null);
  const [lastUrl, setLastUrl] = useState('');
  const requestRef = useRef(0);

  const inspect = useCallback(async (url: string) => {
    const token = requestRef.current + 1;
    requestRef.current = token;
    setLastUrl(url);
    setPhase('parsing');
    setProblem(null);
    setVideo(null);
    setDownloadId(null);

    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      setProblem({ code: 'OFFLINE', state: 'offline', message: states.offline });
      setPhase('error');
      return;
    }

    try {
      const result = await inspectVideo(url);
      if (requestRef.current !== token) return;
      setVideo(result.video);
      setDownloadId(result.download_id);
      setPhase('ready');
    } catch (error) {
      if (requestRef.current !== token) return;
      setProblem(problemFromError(error));
      setPhase('error');
    }
  }, []);

  const reset = useCallback(() => {
    requestRef.current += 1;
    setPhase('idle');
    setVideo(null);
    setDownloadId(null);
    setProblem(null);
    setLastUrl('');
  }, []);

  return { phase, video, downloadId, problem, lastUrl, inspect, reset };
}
