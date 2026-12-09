export function downloadCsvFile(content: BlobPart[], filename: string) {
  const blob = new Blob(content, { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.hidden = true;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();

  // Keep the object URL alive briefly so browsers can begin the download.
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
