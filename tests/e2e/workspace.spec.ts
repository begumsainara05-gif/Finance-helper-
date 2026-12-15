import { expect, test, type Page } from "@playwright/test";

const record = {
  supplier_gstin: "18AABCA1234F1Z5",
  recipient_gstin: "18AACCN5678G1Z2",
  document_type: "invoice",
  invoice_number: "INV-001",
  invoice_date: "2026-11-01",
  taxable_value: "1000.00",
  igst: "180.00",
  cgst: "0.00",
  sgst: "0.00",
  cess: "0.00",
  source_row: 2
};

const reconciliationResult = {
  rules_version: "browser-smoke-v1",
  gstr2b_count: 1,
  purchase_count: 1,
  result_count: 1,
  category_counts: { exact_match: 1 },
  results: [{
    category: "exact_match",
    match_key: {
      supplier_gstin: record.supplier_gstin,
      document_type: "invoice",
      invoice_number: record.invoice_number
    },
    gstr2b_rows: [2],
    purchase_rows: [2],
    differences: [],
    explanation: "Synthetic browser test: all compared fields match."
  }],
  disclaimer: "Synthetic test result only."
};

async function mockPreviewApi(page: Page) {
  await page.route("**/api/v1/health", route =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "ok" })
    })
  );

  await page.route("**/api/v1/reconciliation/imports/preview**", async route => {
    const url = new URL(route.request().url());
    const sourceType = url.searchParams.get("source_type");
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        source_type: sourceType,
        file_sha256: "a".repeat(64),
        valid_record_count: 1,
        invalid_record_count: 0,
        records: [record],
        preview: [record],
        errors: [],
        errors_truncated: false,
        persisted: false
      })
    });
  });

  await page.route("**/api/v1/reconciliation/preview", route =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(reconciliationResult)
    })
  );
}

test("desktop navigation and client filtering work in Chromium", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await mockPreviewApi(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Good evening" })).toBeVisible();

  await page.getByRole("button", { name: "Clients", exact: true }).click();
  await expect(page.locator(".welcome-row h1")).toBeVisible();
  await page.getByPlaceholder("Search clients or GSTIN").fill("Northstar");

  await expect(page.getByText("Northstar Traders")).toBeVisible();
  await expect(page.getByText("Aarav Industries Pvt. Ltd.")).toHaveCount(0);
  expect(pageErrors).toEqual([]);
});

test("mobile navigation opens, navigates and closes at a phone viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockPreviewApi(page);
  await page.goto("/");

  await page.getByRole("button", { name: "Open navigation" }).click();
  const sidebar = page.locator(".sidebar");
  await expect(sidebar).toHaveClass(/sidebar-open/);
  await sidebar.getByRole("button", { name: "Clients", exact: true }).click();

  await expect(page.locator(".welcome-row h1")).toBeVisible();
  await expect(sidebar).not.toHaveClass(/sidebar-open/);
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
});

test("review note can be submitted with the keyboard in a real browser", async ({ page }) => {
  await mockPreviewApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: /^Exceptions/ }).click();

  const note = page.getByPlaceholder("Add a review note…");
  await note.fill("Chromium keyboard review smoke test");
  const addNote = page.getByRole("button", { name: "Add note" });
  await expect(addNote).toBeEnabled();
  await addNote.focus();
  await page.keyboard.press("Enter");

  await expect(page.getByText("Chromium keyboard review smoke test")).toBeVisible();
  await expect(note).toHaveValue("");
});

test("report export triggers a browser download after a synthetic reconciliation", async ({ page }) => {
  await mockPreviewApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Reconciliation", exact: true }).click();

  const fileInputs = page.locator('input[type="file"]');
  await fileInputs.nth(0).setInputFiles({
    name: "synthetic-gstr2b.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("synthetic gstr2b fixture")
  });
  await fileInputs.nth(1).setInputFiles({
    name: "synthetic-purchase-register.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("synthetic purchase fixture")
  });

  await page.getByRole("button", { name: /Validate & reconcile/ }).click();
  await expect(page.getByRole("heading", { name: "Reconciliation preview" })).toBeVisible();
  await page.getByRole("button", { name: "Reports", exact: true }).click();

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export workpaper" }).click()
  ]);
  expect(download.suggestedFilename()).toBe("finance-helper-latest-reconciliation-workpaper.csv");
  expect(await download.failure()).toBeNull();
});


test("overview KPI cards open the correct workspace instead of behaving like static labels", async ({ page }) => {
  await mockPreviewApi(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Good evening" })).toBeVisible();

  await page.getByRole("button", { name: /^Total clients:/ }).click();
  await expect(page.locator(".welcome-row h1")).toHaveText("Clients");

  await page.locator(".main-nav").getByRole("button", { name: "Overview", exact: true }).click();
  await page.getByRole("button", { name: /^Invoices processed:/ }).click();
  await expect(page.locator(".welcome-row h1")).toHaveText("Reconciliation");

  await page.locator(".main-nav").getByRole("button", { name: "Overview", exact: true }).click();
  await page.getByRole("button", { name: /^Exact matches:/ }).click();
  await expect(page.locator(".welcome-row h1")).toHaveText("Reconciliation");

  await page.locator(".main-nav").getByRole("button", { name: "Overview", exact: true }).click();
  await page.getByRole("button", { name: /^Open exceptions:/ }).click();
  await expect(page.locator(".welcome-row h1")).toHaveText("Exceptions");
});

test("welcome actions update for the selected workspace", async ({ page }) => {
  await mockPreviewApi(page);
  await page.goto("/");
  const actions = page.locator(".welcome-actions");

  await expect(actions).toContainText("View clients");
  await expect(actions).toContainText("New reconciliation");

  await page.getByRole("button", { name: "Clients", exact: true }).click();
  await expect(actions).toContainText("Overview");
  await expect(actions).toContainText("New reconciliation");
  await expect(actions).not.toContainText("View clients");

  await page.getByRole("button", { name: "Reconciliation", exact: true }).click();
  await expect(actions).toContainText("View clients");
  await expect(actions).toContainText("View reports");
  await expect(actions).not.toContainText("New reconciliation");

  await page.locator(".main-nav").getByRole("button", { name: /^Exceptions/ }).click();
  await expect(actions).toContainText("View clients");
  await expect(actions).toContainText("New reconciliation");

  await page.getByRole("button", { name: "Reports", exact: true }).click();
  await expect(actions).toContainText("View exceptions");
  await expect(actions).toContainText("New reconciliation");

  await page.getByRole("button", { name: "Team", exact: true }).click();
  await expect(actions).toContainText("Overview");
  await expect(actions).toContainText("View clients");

  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(actions).toContainText("Overview");
  await expect(actions).toContainText("View clients");
});


test("Practice overview month selector exposes a rolling range and updates selection", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await mockPreviewApi(page);
  await page.goto("/");
  const month = page.getByRole("combobox", { name: "Practice overview month" });
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit"
  }).formatToParts(new Date());
  const currentYear = Number(parts.find(part => part.type === "year")?.value);
  const currentMonth = parts.find(part => part.type === "month")?.value;
  await expect(month.locator("option")).toHaveCount(48);
  await expect(month.locator("option").first()).toHaveText(`January ${currentYear - 2}`);
  await expect(month.locator("option").last()).toHaveText(`December ${currentYear + 1}`);
  await expect(month).toHaveValue(`${currentYear}-${currentMonth}`);
  await month.selectOption(`${currentYear}-10`);
  await expect(month).toHaveValue(`${currentYear}-10`);
  await month.selectOption(`${currentYear}-12`);
  await expect(month).toHaveValue(`${currentYear}-12`);
  expect(pageErrors).toEqual([]);
});

test("all seven workspace sections render without browser runtime errors", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await mockPreviewApi(page);
  await page.goto("/");
  for (const section of ["Clients", "Reconciliation", "Exceptions", "Reports", "Team", "Settings", "Overview"]) {
    await page.locator(".sidebar").getByRole("button", { name: new RegExp("^" + section) }).click();
    await expect(page.locator(".breadcrumb strong")).toHaveText(section);
    await expect(page.locator(".welcome-row h1")).toBeVisible();
  }
  expect(pageErrors).toEqual([]);
});

test("workspace sections remain within common phone, tablet and desktop viewport widths", async ({ page }) => {
  await mockPreviewApi(page);
  const pageErrors: string[] = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  for (const width of [320, 360, 390, 430, 768, 820, 1024, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    for (const section of ["Overview", "Clients", "Reconciliation", "Exceptions", "Reports", "Team", "Settings"]) {
      const nav = page.locator(".sidebar");
      if (width <= 760 && !(await nav.evaluate(element => element.classList.contains("sidebar-open")))) {
        await page.getByRole("button", { name: "Open navigation" }).click();
      }
      await nav.getByRole("button", { name: new RegExp("^" + section) }).click();
      await expect(page.locator(".breadcrumb strong")).toHaveText(section);
      await expect(page.locator(".welcome-row h1")).toBeVisible();
      const dimensions = await page.evaluate(() => ({
        viewport: document.documentElement.clientWidth,
        document: document.documentElement.scrollWidth,
        body: document.body.scrollWidth
      }));
      expect(dimensions.document, `document overflow at ${width}px in ${section}`).toBeLessThanOrEqual(width);
      expect(dimensions.body, `body overflow at ${width}px in ${section}`).toBeLessThanOrEqual(width);
    }
  }
  expect(pageErrors).toEqual([]);
});

test("keyboard users can skip navigation and reach the main workspace", async ({ page }) => {
  await mockPreviewApi(page);
  await page.goto("/");

  await expect(page.getByRole("main")).toHaveCount(1);
  await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toHaveCount(1);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.locator(".skip-link")).toHaveAttribute("href", "#workspace-content");

  await page.keyboard.press("Tab");
  const skipLink = page.locator(".skip-link");
  await expect(skipLink).toBeFocused();

  const focusStyles = await skipLink.evaluate(element => {
    const style = getComputedStyle(element);
    return style.outlineStyle !== "none" && style.outlineWidth !== "0px";
  });
  expect(focusStyles).toBeTruthy();

  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
});
