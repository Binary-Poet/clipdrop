import { useCallback, useEffect, useRef, useState } from 'react';
import { cancelDownload, createDownload, getDownloadTask, toApiError } from '../lib/api';
import { problemFromCode, problemFromError, type UiProblem } from '../lib/problem';
import type { DownloadTaskResponse } from '../types';

const POLL_INTERVAL_MS = 1000;
const POLL_MAX_INTERVAL_MS = 8000;

export type DownloadPhase =
  | 'idle'
  | 'creating'
  | 'active'
  | 'completed'
  | 'expired'
  | 'failed'
  | 'cancelled'
  | 'interrupted';

export interface DownloadController {
  phase: DownloadPhase;
  task: DownloadTaskResponse | null;
  progress: number;
  problem: UiProblem | null;
  cancelling: boolean;
  start: (downloadId: string) => Promise<void>;
  cancel: () => Promise<void>;
  retry: () => void;
  reset: () => void;
}

export function useDownloadTask(): DownloadController {
  const [phase, setPhase] = useState<DownloadPhase>('idle');
  const [task, setTask] = useState<DownloadTaskResponse | null>(null);
  const [problem, setProblem] = useState<UiProblem | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [pollNonce, setPollNonce] = useState(0);

  const requestRef = useRef(0);
  const downloadIdRef = useRef<string | null>(null);
  const taskIdRef = useRef<string | null>(null);

  const start = useCallback(async (downloadId: string) => {
    const token = requestRef.current + 1;
    requestRef.current = token;
    downloadIdRef.current = downloadId;
    taskIdRef.current = null;
    setTaskId(null);
    setTask(null);
    setProblem(null);
    setPhase('creating');

    try {
      const created = await createDownload(downloadId);
      if (requestRef.current !== token) return;
      taskIdRef.current = created.task_id;
      setTaskId(created.task_id);
      setPhase('active');
    } catch (error) {
      if (requestRef.current !== token) return;
      setProblem(problemFromError(error));
      setPhase('failed');
    }
  }, []);

  const cancel = useCallback(async () => {
    const id = taskIdRef.current;
    if (!id) return;
    setCancelling(true);
    try {
      await cancelDownload(id);
      setPhase('cancelled');
    } catch (error) {
      const apiError = toApiError(error);
      // 任务已结束、不可取消：保持当前阶段，交由轮询结果决定展示
      if (apiError.code !== 'TASK_NOT_CANCELLABLE') {
        setProblem(problemFromError(apiError));
        setPhase('failed');
      }
    } finally {
      setCancelling(false);
    }
  }, []);

  const retry = useCallback(() => {
    if (phase === 'interrupted' && taskIdRef.current) {
      setProblem(null);
      setPhase('active');
      setPollNonce((value) => value + 1);
      return;
    }
    if (downloadIdRef.current) void start(downloadIdRef.current);
  }, [phase, start]);

  const reset = useCallback(() => {
    requestRef.current += 1;
    downloadIdRef.current = null;
    taskIdRef.current = null;
    setTaskId(null);
    setTask(null);
    setProblem(null);
    setCancelling(false);
    setPhase('idle');
  }, []);

  useEffect(() => {
    if (!taskId) return;
    if (phase !== 'active' && phase !== 'completed') return;

    let disposed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let delay = POLL_INTERVAL_MS;

    const schedule = () => {
      timer = setTimeout(() => {
        void run();
      }, delay);
    };

    const run = async () => {
      try {
        const next = await getDownloadTask(taskId);
        if (disposed) return;
        delay = POLL_INTERVAL_MS;
        setTask(next);

        if (next.status === 'completed') {
          setPhase('completed');
          schedule();
          return;
        }
        if (next.status === 'expired') {
          setPhase('expired');
          return;
        }
        if (next.status === 'failed') {
          if (next.error?.code === 'CANCELLED') {
            setPhase('cancelled');
          } else {
            setProblem(problemFromCode(next.error?.code, next.error?.message));
            setPhase('failed');
          }
          return;
        }
        setPhase('active');
        schedule();
      } catch (error) {
        if (disposed) return;
        const apiError = toApiError(error);
        if (apiError.status === 429) {
          delay = Math.min(delay * 2, POLL_MAX_INTERVAL_MS);
          schedule();
          return;
        }
        if (
          apiError.status === 410 ||
          apiError.code === 'TASK_EXPIRED' ||
          apiError.code === 'TASK_NOT_FOUND'
        ) {
          setPhase('expired');
          return;
        }
        setProblem(problemFromError(apiError));
        setPhase(apiError.kind === 'api' ? 'failed' : 'interrupted');
      }
    };

    schedule();
    return () => {
      disposed = true;
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [taskId, pollNonce, phase]);

  return {
    phase,
    task,
    progress: task?.progress ?? 0,
    problem,
    cancelling,
    start,
    cancel,
    retry,
    reset,
  };
}
