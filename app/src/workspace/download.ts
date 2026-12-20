/** Save a blob as a file from the page (the browser's own download, nothing leaves this computer). */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  document.body.append(link);
  link.click();
  link.remove();
  // The download starts from the URL after the click returns, so release it a little later.
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
