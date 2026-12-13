import { expect, test } from "@playwright/test";

test("CSV picker rejects unsupported, empty and oversized files before upload", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Reconciliation", exact: true }).click();

  const gstrFile = page.getByLabel("GSTR-2B records");
  const runButton = page.getByRole("button", { name: /Validate & reconcile/ });

  await gstrFile.setInputFiles({
    name: "not-a-csv.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not csv")
  });
  await expect(page.getByRole("alert")).toContainText("Choose a file with the .csv extension.");
  await expect(runButton).toBeDisabled();

  await gstrFile.setInputFiles({
    name: "empty.csv",
    mimeType: "text/csv",
    buffer: Buffer.alloc(0)
  });
  await expect(page.getByRole("alert")).toContainText("The selected CSV file is empty.");
  await expect(runButton).toBeDisabled();

  await gstrFile.setInputFiles({
    name: "oversized.csv",
    mimeType: "text/csv",
    buffer: Buffer.alloc(4 * 1024 * 1024 + 1, "x")
  });
  await expect(page.getByRole("alert")).toContainText("exceeds the 4 MiB file limit.");
  await expect(runButton).toBeDisabled();
});
