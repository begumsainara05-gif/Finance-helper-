import { afterEach, describe, expect, it, vi } from "vitest";
import { downloadCsvFile, escapeCsvCell } from "../../src/utils/downloadCsv";

describe("downloadCsvFile", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("starts a named CSV download and delays object URL revocation", () => {
    vi.useFakeTimers();
    const createObjectURL = vi.fn().mockReturnValue("blob:finance-helper-test");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
      expect(this.download).toBe("sample.csv");
      expect(this.href).toBe("blob:finance-helper-test");
      expect(this.parentElement).toBe(document.body);
    });

    downloadCsvFile(["header\r\nvalue"], "sample.csv");

    expect(createObjectURL).toHaveBeenCalledOnce();
    const blob = createObjectURL.mock.calls[0][0] as Blob;
    expect(blob.type).toBe("text/csv;charset=utf-8");
    expect(click).toHaveBeenCalledOnce();
    expect(document.querySelector('a[download="sample.csv"]')).toBeNull();
    expect(revokeObjectURL).not.toHaveBeenCalled();

    vi.advanceTimersByTime(999);
    expect(revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:finance-helper-test");
  });
});


describe("escapeCsvCell", () => {
  it.each([
    ["=1+1", "'=1+1"],
    ["+SUM(A1:A2)", "'+SUM(A1:A2)"],
    ["@SUM(A1)", "'@SUM(A1)"],
    ["-1+2", "'-1+2"],
    ["\\t=1+1", "'\\t=1+1"],
    ["\\r=1+1", "'\\r=1+1"],
    ["\\n=1+1", "'\\n=1+1"],
    ["  =1+1", "'  =1+1"],
  ])("neutralizes formula-prefixed cell %j", (input, expected) => {
    expect(escapeCsvCell(input)).toBe('"'+expected+'"');
  });

  it("quotes cells and doubles embedded quotes without changing ordinary text", () => {
    expect(escapeCsvCell('Supplier "North"')).toBe('"Supplier ""North"""');
    expect(escapeCsvCell("INV-001")).toBe('"\'INV-001"');
    expect(escapeCsvCell("18AABCA1234F1Z5")).toBe('"18AABCA1234F1Z5"');
    expect(escapeCsvCell(null)).toBe('""');
  });
});
