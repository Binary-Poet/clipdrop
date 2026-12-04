import { useCallback, useEffect, useRef, useState } from 'react';
import { DownloadButton } from './components/DownloadButton';
import { Footer } from './components/Footer';
import { Hero } from './components/Hero';
import { OfflineBanner } from './components/OfflineBanner';
import { ProgressBar } from './components/ProgressBar';
import { StatePanel, toneForState } from './components/StatePanel';
import { Steps } from './components/Steps';
import { TopBar } from './components/TopBar';
import { UrlInput, type FieldMessage } from './components/UrlInput';
import { VideoCard } from './components/VideoCard';
import { useDownloadTask } from './hooks/useDownloadTask';
import { useInspect } from './hooks/useInspect';
import { useOnline } from './hooks/useOnline';
import { copy, states } from './lib/copy';
import { resolveDownloadUrl, triggerBrowserDownload } from './lib/download';
import { validateTikTokUrl } from './lib/url';

export default function App() {
  const online = useOnline();
  const inspect = useInspect();
  const download = useDownloadTask();
  const [url, setUrl] = useState('');
  const [fieldMessage, setFieldMessage] = useState<FieldMessage | null>(null);
  const triggeredTaskRef = useRef<string | null>(null);

  const handleUrlChange = useCallback((value: string) => {
    setUrl(value);
    setFieldMessage(null);
  }, []);

  const handleSubmit = useCallback(() => {
    const check = validateTikTokUrl(url);
    if (!check.ok) {
      // Drop the previous result so a stale download button can never act on a
      // different video than the one now in the input.
      download.reset();
      inspect.reset();
      setFieldMessage({ text: states[check.reason], tone: 'error' });
      return;
    }
    setFieldMessage(null);
    download.reset();
    void inspect.inspect(check.url);
  }, [url, inspect, download]);

  const handleReparse = useCallback(() => {
    const check = validateTikTokUrl(inspect.lastUrl || url);
    if (!check.ok) {
      setFieldMessage({ text: states[check.reason], tone: 'error' });
      return;
    }
    setFieldMessage(null);
    download.reset();
    void inspect.inspect(check.url);
  }, [inspect, download, url]);

  useEffect(() => {
    const task = download.task;
    if (download.phase !== 'completed' || !task) return;
    if (triggeredTaskRef.current === task.task_id) return;
    triggeredTaskRef.current = task.task_id;
    triggerBrowserDownload(resolveDownloadUrl(task));
  }, [download.phase, download.task]);

  const inlineLinkError =
    inspect.phase === 'error' && inspect.problem?.state === 'invalidLink' ? inspect.problem : null;
  const panelProblem =
    inspect.phase === 'error' && inspect.problem && !inlineLinkError ? inspect.problem : null;
  const activeFieldMessage: FieldMessage | null =
    fieldMessage ?? (inlineLinkError ? { text: inlineLinkError.message, tone: 'error' } : null);

  const renderDownloadArea = (downloadId: string) => {
    const { phase, task, progress, problem, cancelling } = download;

    if (phase === 'creating') {
      return (
        <div className="space-y-3">
          <StatePanel tone="loading" message={copy.download.preparing} />
          <DownloadButton label={copy.actions.download} disabled />
        </div>
      );
    }

    if (phase === 'active') {
      return (
        <div className="space-y-3">
          <StatePanel tone="loading" message={copy.download.preparing} />
          <ProgressBar value={progress} label={copy.download.progressLabel} />
          <DownloadButton
            label={copy.actions.cancel}
            variant="secondary"
            onClick={() => {
              void download.cancel();
            }}
            disabled={cancelling}
          />
        </div>
      );
    }

    if (phase === 'completed' && task) {
      return (
        <div className="space-y-3">
          <StatePanel tone="success" message={states.downloadReady} />
          <DownloadButton label={copy.actions.download} href={resolveDownloadUrl(task)} />
        </div>
      );
    }

    if (phase === 'expired') {
      // 已成功触发过下载的任务会因后端清理文件而变为 expired：这不是失败
      const delivered = task !== null && triggeredTaskRef.current === task.task_id;
      return (
        <StatePanel
          tone={delivered ? 'success' : 'error'}
          message={delivered ? copy.download.saved : states.taskExpired}
          action={{ label: copy.actions.reparse, onClick: handleReparse }}
        />
      );
    }

    if (phase === 'cancelled') {
      return (
        <div className="space-y-3">
          <p className="text-sm text-muted">{copy.download.cancelled}</p>
          <DownloadButton
            label={copy.actions.download}
            onClick={() => {
              void download.start(downloadId);
            }}
          />
        </div>
      );
    }

    if (phase === 'failed' || phase === 'interrupted') {
      const expired = problem?.state === 'taskExpired';
      return (
        <StatePanel
          tone="error"
          message={problem?.message ?? copy.requestFailed}
          action={
            expired
              ? { label: copy.actions.reparse, onClick: handleReparse }
              : { label: copy.actions.retry, onClick: download.retry }
          }
        />
      );
    }

    return (
      <DownloadButton
        label={copy.actions.download}
        onClick={() => {
          void download.start(downloadId);
        }}
      />
    );
  };

  const downloadId = inspect.downloadId;

  return (
    <div className="flex min-h-dvh flex-col bg-page text-body">
      <OfflineBanner online={online} />
      <TopBar />

      <main className="safe-x mx-auto w-full max-w-[600px] flex-1 pt-6 sm:pt-10">
        <section className="rounded-container border border-divider bg-card p-5 sm:p-7">
          <Hero />
          <UrlInput
            value={url}
            onChange={handleUrlChange}
            onSubmit={handleSubmit}
            onPasteError={() => setFieldMessage({ text: copy.input.clipboardDenied, tone: 'muted' })}
            message={activeFieldMessage}
            disabled={inspect.phase === 'parsing'}
          />

          {inspect.phase === 'parsing' && (
            <StatePanel tone="loading" message={states.parsing} className="mt-5" />
          )}

          {panelProblem && (
            <StatePanel
              tone={panelProblem.state ? toneForState[panelProblem.state] : 'error'}
              message={panelProblem.message}
              className="mt-5"
              action={{ label: copy.actions.retry, onClick: handleReparse }}
            />
          )}
        </section>

        {inspect.phase === 'ready' && inspect.video && downloadId && (
          <VideoCard key={downloadId} video={inspect.video} file={download.task?.file ?? null}>
            {renderDownloadArea(downloadId)}
          </VideoCard>
        )}

        <Steps />
      </main>

      <Footer />
    </div>
  );
}
