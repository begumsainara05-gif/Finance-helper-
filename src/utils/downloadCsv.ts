export function escapeCsvCell(value: unknown): string {
  const raw = String(value ?? "");
  // Spreadsheet applications may interpret cells beginning with formula
  // markers as executable formulas. Prefix an apostrophe before CSV quoting.
  const safe = /^\\s*[=+@-]/.test(raw) ? "'" + raw : raw;
  return '"' + safe.replace(/"/g, '""') + '"';
}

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
