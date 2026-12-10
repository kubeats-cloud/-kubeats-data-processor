import type { DownloadedFile } from "@/services/api";

/** Hand a fetched file to the browser, then release the object URL. */
export function saveFile({ blob, filename }: DownloadedFile): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // revoke on the next tick so Safari has started the download
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
