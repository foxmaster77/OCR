import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const SCREENSHOT_DIR = path.join(REPO_ROOT, "frontend", "test-results", "browser-qa");
const RUNTIME_FILE = path.join(__dirname, ".runtime.json");

function getFixturesDir() {
  const raw = JSON.parse(fs.readFileSync(RUNTIME_FILE, "utf-8"));
  return raw.fixturesDir;
}

async function shot(page, viewportTag, name) {
  const dir = path.join(SCREENSHOT_DIR, viewportTag);
  fs.mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
}

async function assertNoHorizontalOverflow(page) {
  const overflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth - window.innerWidth;
  });
  expect(overflow).toBeLessThanOrEqual(2);
}

test.describe("PHARMA OCR Complete Browser E2E Verification", () => {
  test("Full 8-view workflow, OCR review, approval, duplicate prevention, exports, and responsive viewports", async ({
    page,
  }) => {
    const consoleErrors = [];
    const pageErrors = [];
    const serverErrors = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });
    page.on("response", (res) => {
      if (res.status() === 404 || res.status() >= 500) serverErrors.push(`${res.status()} ${res.url()}`);
    });

    const fixturesDir = getFixturesDir();
    const nativePdf = path.join(fixturesDir, "pw_native_invoice.pdf");
    const missingBatchPdf = path.join(fixturesDir, "pw_missing_batch.pdf");
    const rotatedPng = path.join(fixturesDir, "pw_rotated_invoice.png");
    const corruptPdf = path.join(fixturesDir, "pw_corrupt.pdf");

    // ------------------------------------------------------------------
    // 1. First-Time Admin Setup + Overview Dashboard + Dark/Light Mode
    // ------------------------------------------------------------------
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Initial administrator setup" })).toBeVisible();
    await page.getByLabel("Username").fill("e2e_admin");
    await page.getByLabel("Full name").fill("E2E Pharmacy Admin");
    await page.getByLabel("Password").fill("AdminPass123");
    await page.getByRole("button", { name: /Create administrator/i }).click();

    await expect(page.getByRole("heading", { name: "Store intelligence." })).toBeVisible();
    await expect(page.getByText(/API OK · DB Connected/)).toBeVisible();
    await expect(page.getByText("e2e_admin (ADMIN)")).toBeVisible();
    await expect(page.getByText("Invoices processed", { exact: true })).toBeVisible();
    await expect(page.getByText("Inventory records", { exact: true })).toBeVisible();
    await expect(page.getByText("Pending review", { exact: true })).toBeVisible();
    await expect(page.getByText("Expiry alerts", { exact: true })).toBeVisible();
    await assertNoHorizontalOverflow(page);
    await shot(page, "desktop-1440x900", "01_overview_initial");

    // Dark / Light mode toggle
    await page.getByRole("button", { name: "Dark" }).click();
    await expect(page.locator("html")).toHaveClass(/dark/);
    await shot(page, "desktop-1440x900", "01b_overview_dark_mode");
    await page.getByRole("button", { name: "Light" }).click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);

    // ------------------------------------------------------------------
    // 2. Scan Invoice (/upload): Corrupted PDF rejection + Native PDF Upload
    // ------------------------------------------------------------------
    await page.getByRole("link", { name: "Scan invoice" }).click();
    await expect(page).toHaveURL(/\/upload$/);
    await expect(page.getByRole("heading", { name: "Scan pharmacy invoice" })).toBeVisible();
    await shot(page, "desktop-1440x900", "02_upload_page");

    // Test corrupted file rejection in UI
    await page.locator('input[type="file"]').setInputFiles(corruptPdf);
    await expect(page.getByText(/Unable to open PDF document|corrupt/i)).toBeVisible();

    // Upload valid native PDF via file input -> redirects to /review/:id
    await expect(page.getByLabel("OCR mode")).toHaveValue("adaptive");
    await page.getByLabel("OCR mode").selectOption("rapid");
    const rapidUpload = page.waitForResponse((response) =>
      response.url().includes("/api/invoices/upload?ocr_mode=rapid"),
    );
    await page.locator('input[type="file"]').setInputFiles(nativePdf);
    expect((await rapidUpload).ok()).toBeTruthy();
    await expect(page).toHaveURL(/\/review\/\d+/, { timeout: 30_000 });
    const firstReviewUrl = page.url();

    // ------------------------------------------------------------------
    // 3. Split-Screen Review Workspace: Preview, BBox Highlight, Edit, Save Draft, Approve
    // ------------------------------------------------------------------
    const previewImg = page.locator('img[alt="Invoice page 1"]');
    await expect(previewImg).toBeVisible();
    await expect
      .poll(async () => previewImg.evaluate((el) => el.naturalWidth))
      .toBeGreaterThan(0);

    // Toggle OCR boxes + Zoom In + Focus Invoice Number to trigger SVG highlight
    await page.getByRole("button", { name: "OCR boxes" }).click();
    await page.getByRole("button", { name: "Zoom in" }).click();
    await page.getByLabel(/Invoice number/i).focus();
    await expect(page.locator("svg rect").first()).toBeVisible();

    // Click row crosshair to highlight product row bbox
    await page.locator('button[title="Highlight source box"]').first().click();

    // Add missing row -> edit -> delete extra row
    await page.getByRole("button", { name: "Add missing row" }).click();
    const deleteButtons = page.locator('button[title="Delete row"]');
    await expect(deleteButtons).toHaveCount(3);
    await deleteButtons.last().click();
    await expect(deleteButtons).toHaveCount(2);

    // Edit first item's Pack field to "10x10" and save draft
    const firstRow = page.locator("tbody tr").first();
    const packInput = firstRow.locator("td").nth(6).locator("input");
    await packInput.fill("10x10");

    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByText("Draft saved and validation re-checked.")).toBeVisible();
    await shot(page, "desktop-1440x900", "03_review_workspace_draft");

    // Approve invoice explicitly
    await page.getByRole("button", { name: /Verify & approve/i }).click();
    await expect(page.getByText(/Approved · 2 Stock Tx Posted/)).toBeVisible();
    await shot(page, "desktop-1440x900", "03b_review_workspace_approved");

    // Reload and verify persistence & locked inputs
    await page.reload();
    await expect(page.getByText(/Approved · 2 Stock Tx Posted/)).toBeVisible();
    await expect(page.getByLabel(/Invoice number/i)).toBeDisabled();

    // ------------------------------------------------------------------
    // 4. Duplicate Invoice Detection (re-upload identical nativePdf on Overview drop zone!)
    // ------------------------------------------------------------------
    await page.goto("/");
    const buffer = fs.readFileSync(nativePdf);
    const dataTransfer = await page.evaluateHandle((bytes) => {
      const dt = new DataTransfer();
      const file = new File([new Uint8Array(bytes)], "pw_duplicate_invoice.pdf", {
        type: "application/pdf",
      });
      dt.items.add(file);
      return dt;
    }, Array.from(buffer));

    const dropZone = page.getByText("Drop your invoice here").locator("..");
    await dropZone.dispatchEvent("drop", { dataTransfer });
    await expect(page).toHaveURL(/\/review\/\d+/, { timeout: 30_000 });
    expect(page.url()).not.toBe(firstReviewUrl);

    await expect(page.getByText(/Identical file hash already exists/i)).toBeVisible();
    await expect(page.getByText(/already exists/i).first()).toBeVisible();

    // Attempting to approve duplicate must be blocked by validation error!
    await page.getByRole("button", { name: /Verify & approve/i }).click();
    await expect(page.getByText(/Cannot approve invoice with unresolved errors/i)).toBeVisible();

    // Reject the duplicate invoice
    await page.getByRole("button", { name: "Reject" }).click();
    await page.getByPlaceholder(/Enter rejection reason/i).fill("Duplicate upload test");
    await page.getByRole("button", { name: "Confirm rejection" }).click();
    await expect(page.getByText("Invoice marked as REJECTED. No inventory changes were applied.")).toBeVisible();

    // ------------------------------------------------------------------
    // 5. Missing Batch Detection + Rejection on pw_missing_batch.pdf
    // ------------------------------------------------------------------
    await page.getByRole("link", { name: "Scan invoice" }).click();
    await page.locator('input[type="file"]').setInputFiles(missingBatchPdf);
    await expect(page).toHaveURL(/\/review\/\d+/, { timeout: 30_000 });
    await expect(page.getByText(/Batch number is missing/i)).toBeVisible();

    // ------------------------------------------------------------------
    // 6. Real PaddleOCR on 90°-Rotated PNG via /upload
    // ------------------------------------------------------------------
    await page.getByRole("link", { name: "Scan invoice" }).click();
    await page.locator('input[type="file"]').setInputFiles(rotatedPng);
    await expect(page).toHaveURL(/\/review\/\d+/, { timeout: 90_000 });
    await expect(page.getByText(/Method: paddleocr/)).toBeVisible();
    await expect(page.getByLabel(/Invoice number/i)).toHaveValue("PW-ROT-103");
    await expect(page.locator("tbody tr").first().locator("td").nth(4).locator("input")).toHaveValue("PAN882");
    await shot(page, "desktop-1440x900", "03c_review_rotated_paddleocr");

    // ------------------------------------------------------------------
    // 7. Inspect Invoice History, Inventory, Suppliers, Reports, Research Lab
    // ------------------------------------------------------------------
    await page.getByRole("link", { name: "Invoice history" }).click();
    await expect(page).toHaveURL(/\/invoices$/);
    await expect(page.getByText("PW-NAT-101").first()).toBeVisible();
    await expect(page.getByText("PW-ROT-103")).toBeVisible();
    await shot(page, "desktop-1440x900", "04_invoice_history");

    // Status filter check
    await page.locator("select").selectOption("APPROVED");
    await expect(page.getByText("PW-NAT-101").first()).toBeVisible();

    // Inventory view
    await page.getByRole("link", { name: "Inventory" }).click();
    await expect(page).toHaveURL(/\/inventory$/);
    await expect(page.getByText("Amoxicillin 500mg Cap")).toBeVisible();
    await expect(page.getByText("AMX701")).toBeVisible();
    await expect(page.getByText("AZT219")).toBeVisible();
    await shot(page, "desktop-1440x900", "05_inventory");

    // Suppliers view + search
    await page.getByRole("link", { name: "Suppliers" }).click();
    await expect(page).toHaveURL(/\/suppliers$/);
    await expect(page.getByText("APEX PHARMA SUPPLIES")).toBeVisible();
    await page.getByPlaceholder(/Search supplier name/i).fill("APEX");
    await page.getByRole("button", { name: "Filter" }).click();
    await expect(page.getByText("APEX PHARMA SUPPLIES")).toBeVisible();
    await shot(page, "desktop-1440x900", "06_suppliers");

    // Reports view + real Excel & CSV downloads
    await page.getByRole("link", { name: "Reports" }).click();
    await expect(page).toHaveURL(/\/reports$/);
    await expect(page.getByText("Excel Workbook (.xlsx)")).toBeVisible();
    await shot(page, "desktop-1440x900", "07_reports");

    const [xlsxDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("link", { name: /Excel Workbook/i }).click(),
    ]);
    expect(xlsxDownload.suggestedFilename()).toBe("pharma_ocr_report.xlsx");
    const xlsxPath = await xlsxDownload.path();
    expect(fs.statSync(xlsxPath).size).toBeGreaterThan(500);

    const [csvDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("link", { name: /Structured CSV/i }).click(),
    ]);
    expect(csvDownload.suggestedFilename()).toBe("pharma_ocr_report.csv");
    const csvContent = fs.readFileSync(await csvDownload.path(), "utf-8");
    expect(csvContent).toContain("PW-NAT-101");

    // Research Lab view
    await page.getByRole("link", { name: "Research Lab" }).click();
    await expect(page).toHaveURL(/\/research-lab$/);
    await expect(page.getByRole("heading", { name: "Intelligence Benchmark" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Synthetic OCR mode comparison" })).toBeVisible();
    await expect(page.getByText("L10_low_quality_skewed_ocr")).toBeVisible();
    await shot(page, "desktop-1440x900", "08_research_lab");

    // Overview after data populated (verify live DB KPIs & Recharts chart)
    await page.getByRole("link", { name: "Overview" }).click();
    await expect(page.getByText("4").first()).toBeVisible(); // 4 invoices processed
    await page.getByRole("button", { name: "30d" }).click();
    await expect(page.getByText("Expiring within 30 days")).toBeVisible();
    await page.getByRole("button", { name: "90d" }).click();
    await shot(page, "desktop-1440x900", "01c_overview_populated");

    // ------------------------------------------------------------------
    // 7b. Prompt 8 Features: Product Master, Adaptive Memory, Bulk Queue, DB Backup
    // ------------------------------------------------------------------
    // Inventory -> Product Master tab
    await page.getByRole("link", { name: "Inventory" }).click();
    await page.getByRole("button", { name: "Product master" }).click();
    await page.getByPlaceholder(/Canonical name/i).fill("Amoxicillin 500mg Cap");
    await page.getByPlaceholder(/Strength/i).fill("500mg");
    await page.getByPlaceholder(/Pack/i).fill("10x10");
    await page.getByRole("button", { name: "Add product" }).click();
    await expect(page.getByText("Amoxicillin 500mg Cap")).toBeVisible();
    await page.getByRole("button", { name: "Stock ledger" }).click();
    await page.locator("select").selectOption("expiring_30");

    // Approved invoice -> Learn supplier layout -> Suppliers Adaptive Memory table
    await page.getByRole("link", { name: "Invoice history" }).click();
    await page.locator("select").selectOption("APPROVED");
    await page.getByRole("button", { name: /Inspect|Review/i }).first().click();
    await expect(page).toHaveURL(/\/review\/\d+/);
    await page.getByRole("button", { name: "Learn supplier layout" }).click();
    await expect(page.getByText(/Saved supplier template v1/i)).toBeVisible();

    await page.getByRole("link", { name: "Suppliers" }).click();
    await expect(page.getByText("Adaptive Supplier Memory (Learned Layout Templates)")).toBeVisible();
    await expect(page.getByText("v1")).toBeVisible();

    // Reports -> SQLite DB Backup download
    await page.getByRole("link", { name: "Reports" }).click();
    await expect(page.getByText("Local Database Backup, Restore & Data Safety")).toBeVisible();
    const [bkpDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("link", { name: /Download DB backup/i }).click(),
    ]);
    expect(bkpDownload.suggestedFilename()).toMatch(/^pharma_ocr_backup_.*\.db$/);

    // Research Lab -> Prompt 8 Before/After + Held-Out Real-World Eval status
    await page.getByRole("link", { name: "Research Lab" }).click();
    await expect(page.getByText("Adaptive + Recovery Accuracy")).toBeVisible();
    await expect(page.getByText(/Real-World Held-Out Evaluation: PENDING_REAL_INVOICES/)).toBeVisible();

    // Security & Access Control Admin view (/security)
    await page.getByRole("link", { name: "Security" }).click();
    await expect(page).toHaveURL(/\/security$/);
    await expect(page.getByRole("heading", { name: /Access control/i })).toBeVisible();
    await page.getByPlaceholder("Username (min 3 chars)").fill("store_op1");
    await page.getByPlaceholder("Full name").fill("Store Operator");
    await page.getByPlaceholder(/Password/i).fill("OperPass123");
    await page.getByRole("button", { name: "Provision user" }).click();
    await expect(page.getByText("store_op1", { exact: true })).toBeVisible();
    await expect(page.getByText("CREATE_USER")).toBeVisible();
    await shot(page, "desktop-1440x900", "09_security_admin");

    // Scan invoice -> Bulk queue mode
    await page.getByRole("link", { name: "Scan invoice" }).click();
    await page.getByRole("button", { name: "Bulk queue" }).click();
    await page.getByLabel("OCR mode").selectOption("precision");
    const precisionUpload = page.waitForResponse((response) =>
      response.url().includes("/api/invoices/bulk-upload?ocr_mode=precision"),
    );
    await page.locator('input[type="file"]').setInputFiles([nativePdf, missingBatchPdf]);
    expect((await precisionUpload).ok()).toBeTruthy();
    await expect(page.getByText(/Batch Job #1/)).toBeVisible();
    await expect(page.getByText("Processed 2 / 2 · Failed 0")).toBeVisible({ timeout: 30_000 });
    await shot(page, "desktop-1440x900", "02b_bulk_queue_completed");

    // ------------------------------------------------------------------
    // 8. Responsive Screenshots & Overflow Checks: Tablet (768x1024) & Mobile (390x844)
    // ------------------------------------------------------------------
    for (const vp of [
      { tag: "tablet-768x1024", width: 768, height: 1024 },
      { tag: "mobile-390x844", width: 390, height: 844 },
    ]) {
      await page.setViewportSize({ width: vp.width, height: vp.height });

      await page.goto("/");
      await expect(page.getByRole("heading", { name: "Store intelligence." })).toBeVisible();
      await assertNoHorizontalOverflow(page);
      await shot(page, vp.tag, "01_overview");

      // Test mobile/tablet drawer navigation
      await page.getByRole("button", { name: "Open navigation" }).click();
      await expect(page.getByRole("button", { name: "Close navigation" })).toBeVisible();
      await page.getByRole("link", { name: "OCR review" }).click();
      await expect(page).toHaveURL(/\/review/);
      await assertNoHorizontalOverflow(page);
      await shot(page, vp.tag, "03_review_workspace");

      for (const routeInfo of [
        { path: "/upload", name: "02_upload" },
        { path: "/invoices", name: "04_invoices" },
        { path: "/inventory", name: "05_inventory" },
        { path: "/suppliers", name: "06_suppliers" },
        { path: "/reports", name: "07_reports" },
        { path: "/research-lab", name: "08_research_lab" },
        { path: "/security", name: "09_security" },
      ]) {
        await page.goto(routeInfo.path);
        await page.waitForLoadState("networkidle");
        await assertNoHorizontalOverflow(page);
        await shot(page, vp.tag, routeInfo.name);
      }
    }

    // Verify zero unexpected errors (note: 400 on intentional corrupt/blocked approval tests are expected HTTP 400, NOT 5xx or uncaught page errors)
    expect(pageErrors).toEqual([]);
    expect(serverErrors).toEqual([]);
    // Filter out expected browser console error log only if browser logs 400 fetch warnings; fail on React/JS errors
    const unexpectedConsoleErrors = consoleErrors.filter(
      (msg) => !msg.includes("status of 400")
    );
    expect(unexpectedConsoleErrors).toEqual([]);
  });
});
