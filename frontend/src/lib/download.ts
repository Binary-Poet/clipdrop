/**
 * 触发浏览器下载：同源 <a download> 点击，不把文件读进 Blob（文件可达 300MB）。
 * 仅接受同源地址，避免把下载指向任意外部来源。
 */
export function triggerBrowserDownload(downloadUrl: string): boolean {
  let target: URL;
  try {
    target = new URL(downloadUrl, window.location.origin);
  } catch {
    return false;
  }
  if (target.origin !== window.location.origin) return false;

  const anchor = document.createElement('a');
  anchor.href = `${target.pathname}${target.search}`;
  anchor.download = '';
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  return true;
}

/** 任务完成后的下载地址；后端未给出 download_url 时回退到合同约定的文件端点 */
export function resolveDownloadUrl(task: { task_id: string; download_url: string | null }): string {
  return task.download_url ?? `/api/v1/downloads/${encodeURIComponent(task.task_id)}/file`;
}
