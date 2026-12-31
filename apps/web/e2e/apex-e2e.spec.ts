import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Download, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

async function readDownloadHead(download: Download, len = 5): Promise<Buffer> {
  const filePath = await download.path();
  if (!filePath) {
    throw new Error("Playwright download path was null.");
  }
  const buf = readFileSync(filePath);
  return buf.subarray(0, len);
}

async function checkOverflow(page: Page, label: string): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
  );
  expect(overflow, `Horizontal overflow detected: ${label}`).toBe(false);
}

async function assertAxeClean(page: Page, label: string): Promise<void> {
  await page.evaluate(async () => {
    const running = document
      .getAnimations()
      .filter((anim) => anim.playState === "running")
      .map((anim) => anim.finished.catch(() => undefined));
    if (running.length > 0) {
      await Promise.race([
        Promise.all(running),
        new Promise((resolve) => window.setTimeout(resolve, 750)),
      ]);
    }
  });
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const blocking = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  if (blocking.length > 0) {
    const summary = blocking
      .map(
        (v) =>
          `[${v.impact}] ${v.id}: ${v.help} (${v.nodes
            .slice(0, 3)
            .map((n) => `${n.target.join(" ")} => ${n.failureSummary ?? ""}`)
            .join(" | ")})`,
      )
      .join("\n");
    throw new Error(`Axe WCAG AA blocking violations on ${label}:\n${summary}`);
  }
  const minor = results.violations.filter(
    (v) => v.impact === "moderate" || v.impact === "minor",
  );
  if (minor.length > 0) {
    console.log(
      `[axe-info:${label}] ${minor.map((m) => `${m.impact}:${m.id}(${m.nodes.length})`).join(", ")}`,
    );
  }
}

async function assertCanvasRendered(page: Page, scopeSelector: string, label: string): Promise<void> {
  const box = await page
    .locator(`${scopeSelector} canvas`)
    .first()
    .boundingBox({ timeout: 10_000 });
  expect(box, `Missing ECharts canvas in ${label}`).not.toBeNull();
  expect(
    (box?.width ?? 0) > 100 && (box?.height ?? 0) > 100,
    `Canvas too small in ${label}: ${JSON.stringify(box)}`,
  ).toBe(true);
}

async function setTheme(page: Page, mode: "oled" | "light"): Promise<void> {
  const current = await page.locator("html").getAttribute("data-theme");
  if (current === mode) {
    return;
  }
  const btnName =
    mode === "light" ? /Switch to Porcelain Light/i : /Switch to Obsidian OLED/i;
  await page.getByRole("button", { name: btnName }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", mode);
  await page.waitForTimeout(120);
}

test("Phase 9 zero-terminal AI setup, dual-theme UX, portal canvas & WCAG AA Axe proof", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const stubUrl = process.env.APEX_E2E_STUB_URL ?? "http://127.0.0.1:18010/v1";

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });

  // 1. Cold start (offline_mode) — Connect AI badge + Step 0 Smart Setup Cards
  await page.emulateMedia({ colorScheme: "dark" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "oled");
  await expect(page.getByText("Drop your data. Get verified answers.")).toBeVisible();
  await expect(page.getByText("E-commerce Sales & Orders")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: /Connect AI provider/i })).toBeVisible();
  await expect(page.getByText("Step 0 (Optional): Connect AI in 30 seconds")).toBeVisible();

  await checkOverflow(page, "onboarding-desktop-oled");
  await assertAxeClean(page, "onboarding-desktop-oled");

  // Expand Step 0 Smart Setup Cards & verify Axe clean in BOTH themes
  await page.getByRole("button", { name: "Connect AI", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Google Gemini" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Local AI / Custom Router" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Offline Analytics Mode" })).toBeVisible();
  await assertAxeClean(page, "ai-setup-cards-desktop-oled");

  await setTheme(page, "light");
  await checkOverflow(page, "onboarding-desktop-light");
  await assertAxeClean(page, "ai-setup-cards-desktop-light");

  await page.setViewportSize({ width: 390, height: 844 });
  await checkOverflow(page, "onboarding-mobile-light");
  await setTheme(page, "oled");
  await checkOverflow(page, "onboarding-mobile-oled");

  // Back to desktop & test 1-click Sample Dataset onboarding in offline mode
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: /E-commerce Sales & Orders/i }).click();

  // 2. Data & Health tab
  await expect(page.getByRole("heading", { name: "Data Quality Score" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByRole("button", { name: "Apply Changes" })).toBeVisible();
  await checkOverflow(page, "data-health-desktop-oled");
  await assertAxeClean(page, "data-health-desktop-oled");

  await setTheme(page, "light");
  await checkOverflow(page, "data-health-desktop-light");
  await assertAxeClean(page, "data-health-desktop-light");

  // Toggle first Switch & apply atomically
  await page.getByRole("switch").first().click();
  await page.getByRole("button", { name: "Apply Changes" }).click();
  await expect(page.getByText(/Quality:/).first()).toBeVisible({ timeout: 20_000 });

  // Switch Data Explorer tabs (Cleaned vs Original Raw)
  await page.getByRole("tab", { name: "Original Raw Data" }).click();
  await expect(page.getByRole("button", { name: /Verify SQL/i })).toBeVisible({ timeout: 15_000 });
  await page.getByRole("tab", { name: "Cleaned Data" }).click();

  // Test Ctrl+K Command Palette
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByText("Navigate")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();

  // 3. Zero-503 auto-intercept: click Build Dashboard while offline -> connect stub router -> auto-resume
  await setTheme(page, "oled");
  await page.getByRole("button", { name: /Build Dashboard|Rebuild/i }).first().click();
  const setupDialog = page.getByRole("dialog", { name: "AI Provider Setup" });
  await expect(setupDialog).toBeVisible({ timeout: 10_000 });
  await expect(setupDialog.getByText(/start building automatically/i)).toBeVisible();
  await assertAxeClean(page, "ai-setup-dialog-oled");

  await setupDialog.getByLabel("Base URL").fill(stubUrl);
  await setupDialog.getByRole("button", { name: "Detect Models & Connect" }).click();
  await expect(page.getByRole("button", { name: /AI Ready/i })).toBeVisible({ timeout: 15_000 });

  // Dashboard auto-resumes via POST SSE with zero server restart!
  await expect(page.getByText("E2E Revenue Dashboard")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByText("Total Revenue")).toBeVisible();
  await expect(page.getByText("Revenue by Category")).toBeVisible();
  await expect(page.getByText("Numbers Verified")).toBeVisible();

  await assertCanvasRendered(page, "main", "overview-chart-card");
  await checkOverflow(page, "overview-desktop-oled");
  await assertAxeClean(page, "overview-desktop-oled");

  await setTheme(page, "light");
  await checkOverflow(page, "overview-desktop-light");
  await assertAxeClean(page, "overview-desktop-light");

  await page.setViewportSize({ width: 390, height: 844 });
  await checkOverflow(page, "overview-mobile-light");
  await page.setViewportSize({ width: 1440, height: 900 });

  // 4. Expanded Chart Dialog — verify non-zero ECharts canvas in Radix portal
  await page.getByRole("button", { name: "Expand Revenue by Category" }).click();
  const expandedDialog = page.getByRole("dialog");
  await expect(expandedDialog).toBeVisible();
  await page.waitForTimeout(300);
  await assertCanvasRendered(page, '[role="dialog"]', "expanded-chart-dialog");
  await page.keyboard.press("Escape");
  await expect(expandedDialog).toBeHidden();

  // 5. Verify Math & SQL Sheet — both themes
  await setTheme(page, "oled");
  await page.getByRole("button", { name: "Verify math for Revenue by Category" }).click();
  await expect(page.getByText(/100% verified/i)).toBeVisible();
  await assertAxeClean(page, "verify-math-sheet-oled");
  await page.getByRole("button", { name: "Technical verification details" }).click();
  await expect(page.getByText("Dataset Version Hash")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);

  await setTheme(page, "light");
  await page.getByRole("button", { name: "Verify math for Revenue by Category" }).click();
  await expect(page.getByText(/100% verified/i)).toBeVisible();
  await assertAxeClean(page, "verify-math-sheet-light");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);

  // 6. Cross-filter drill-down & Clear all filters
  const qBtn = page.getByRole("button", { name: "Q", exact: true }).first();
  if (await qBtn.isVisible()) {
    await qBtn.click();
    await expect(page.getByRole("button", { name: "Clear all filters" })).toBeVisible({
      timeout: 15_000,
    });
    await page.getByRole("button", { name: "Clear all filters" }).click();
  }

  // 7. Ask AI Copilot Sheet — starter chip, inline canvas in portal, Pin to Overview, Axe both themes
  await page.getByRole("button", { name: /^Ask AI$/i }).click();
  await expect(page.getByText(/Analyzing all .* rows/i)).toBeVisible();
  await assertAxeClean(page, "ask-ai-sheet-light");

  // Click schema-aware starter chip ("Why did ... change?")
  await page.getByRole("button", { name: /Why did .* change\?/i }).click();
  await expect(page.getByText(/Variance decomposition completed/i)).toBeVisible({
    timeout: 30_000,
  });
  await page.waitForTimeout(350);
  await assertCanvasRendered(page, '[role="dialog"]', "ask-ai-inline-chart");
  await page.getByRole("button", { name: "Pin to Overview" }).click();
  await expect(page.getByRole("button", { name: "Pinned" })).toBeVisible({ timeout: 15_000 });

  await page.keyboard.press("Escape");
  await expect(page.getByText(/Pinned from Ask AI \(1\)/i)).toBeVisible();

  // Check Ask AI Sheet in OLED mode too
  await setTheme(page, "oled");
  await page.getByRole("button", { name: /^Ask AI$/i }).click();
  await page.waitForTimeout(250);
  await assertAxeClean(page, "ask-ai-sheet-oled");
  await page.keyboard.press("Escape");

  // 8. Predict & What-If Studio — Forecast, Anomaly Alerts, What-If Simulator
  await page.getByRole("button", { name: "Predict & What-If" }).click();
  await expect(page.getByRole("heading", { name: "Predict & What-If" })).toBeVisible();
  await page.getByRole("button", { name: "Run Forecast" }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Forecast" }).getByText(/Forecast Accuracy:/i),
  ).toBeVisible({ timeout: 25_000 });
  await page.waitForTimeout(250);
  await assertCanvasRendered(page, '[role="tabpanel"]', "forecast-panel");
  await assertAxeClean(page, "predict-forecast-oled");

  await setTheme(page, "light");
  await assertAxeClean(page, "predict-forecast-light");

  // Anomaly Alerts tab
  await page.getByRole("tab", { name: "Anomaly Alerts" }).click();
  const zSlider = page.getByRole("slider").first();
  await zSlider.focus();
  await zSlider.press("Home");
  await page.getByRole("button", { name: "Scan Anomalies" }).click();
  await expect(page.getByText(/alert\(s\) found/i)).toBeVisible({ timeout: 25_000 });
  const explainBtn = page.getByRole("button", { name: "Explain why this happened" }).first();
  if (await explainBtn.isVisible()) {
    await explainBtn.click();
    await expect(page.getByText(/Why it changed:/i)).toBeVisible({ timeout: 20_000 });
  }
  await assertAxeClean(page, "predict-anomalies-light");

  // What-If Simulator tab
  await page.getByRole("tab", { name: "What-If Simulator" }).click();
  await expect(page.getByText("Exact Formula Mode")).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(250);
  await assertCanvasRendered(page, '[role="tabpanel"]', "simulator-panel");
  await page.getByRole("button", { name: "Upside" }).click();
  await page.waitForTimeout(450);
  await assertAxeClean(page, "predict-simulator-light");
  await setTheme(page, "oled");
  await assertAxeClean(page, "predict-simulator-oled");
  await checkOverflow(page, "predict-desktop-oled");

  // 9. Exports Hub — Axe both themes + real %PDF- & PK downloads
  await page.getByRole("button", { name: "Exports" }).click();
  await expect(page.getByRole("heading", { name: "Exports" })).toBeVisible();
  await assertAxeClean(page, "exports-desktop-oled");
  await setTheme(page, "light");
  await assertAxeClean(page, "exports-desktop-light");

  const [pdfDl] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download PDF Report" }).click(),
  ]);
  expect((await readDownloadHead(pdfDl, 5)).toString("ascii")).toBe("%PDF-");

  const [pptxDl] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download PowerPoint Deck" }).click(),
  ]);
  expect((await readDownloadHead(pptxDl, 2)).toString("ascii")).toBe("PK");

  // 9.5 Disconnect AI from header badge & confirm offline analytics still work
  await page.getByRole("button", { name: /AI Ready/i }).click();
  const manageDialog = page.getByRole("dialog", { name: "AI Provider Setup" });
  await expect(manageDialog).toBeVisible();
  await manageDialog.getByRole("button", { name: "Disconnect" }).click();
  await expect(manageDialog.getByRole("heading", { name: "Google Gemini" })).toBeVisible({
    timeout: 10_000,
  });
  await page.keyboard.press("Escape");
  await expect(manageDialog).toBeHidden();
  await expect(page.getByRole("button", { name: /Connect AI provider/i })).toBeVisible({
    timeout: 10_000,
  });

  // Offline Predictive analytics still work after Disconnect
  await page.getByRole("button", { name: "Predict & What-If" }).click();
  await page.getByRole("tab", { name: "What-If Simulator" }).click();
  await expect(page.getByText("Exact Formula Mode")).toBeVisible({ timeout: 15_000 });

  // 10. Workspace History reload, rename, delete
  await page.reload({ waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Open workspace history" }).click();
  await expect(page.getByText("E-commerce Sales & Orders").first()).toBeVisible();
  await expect(page.getByText(/1 pinned/i)).toBeVisible();

  await page.getByRole("button", { name: "Rename E-commerce Sales & Orders" }).click();
  await page.getByLabel("New workspace name").fill("E2E Renamed Dataset");
  await page.getByRole("button", { name: "Save workspace name" }).click();
  await expect(page.getByText("E2E Renamed Dataset").first()).toBeVisible({ timeout: 10_000 });

  await page.getByRole("button", { name: "Delete E2E Renamed Dataset" }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("No matching local datasets.")).toBeVisible({ timeout: 10_000 });

  // Close sheet & verify mobile overflow
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 390, height: 844 });
  await checkOverflow(page, "post-delete-mobile");

  expect(pageErrors, `Uncaught page errors: ${pageErrors.join(" | ")}`).toEqual([]);
  expect(consoleErrors, `Console errors: ${consoleErrors.join(" | ")}`).toEqual([]);
});
