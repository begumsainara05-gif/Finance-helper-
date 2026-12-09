import { afterEach, describe, expect, it, vi } from "vitest";
import { downloadCsvFile } from "../../src/utils/downloadCsv";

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
