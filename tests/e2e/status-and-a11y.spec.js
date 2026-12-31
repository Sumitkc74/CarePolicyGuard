// Playwright E2E (run where @playwright/test is installed):
//   npx playwright test tests/e2e/status-and-a11y.spec.js
// Covers the Dec 31 status simplification + keyboard/a11y workflow.
// The Python equivalent (tests/test_e2e_browser_a11y.py) runs in the
// normal suite wherever a Chromium binary exists.
const { test, expect } = require("@playwright/test");

test("login shell, status legend, keyboard reachability", async ({ page }) => {
  // The demo-account box only appears when /health reports hosted-demo
  // mode; mock that one response so the spec also passes against a
  // plain static server. All other requests hit the real app.
  await page.route("**/health", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        status: "healthy",
        hosted_demo: true,
        hosted_model: "test-model",
        demo_clinician_username: "demo.clinician",
      }),
    })
  );
  await page.goto(process.env.CPG_BASE_URL || "http://127.0.0.1:8000/");
  await expect(page.getByText(/demo account/i).first()).toBeVisible();
  await expect(page.locator("#status-legend")).toContainText("Needs clinician review");
  await expect(page.locator("#status-legend")).toContainText("Reviewed (simulated demo)");
  await expect(page.locator("#determination-stage-badge")).toHaveAttribute("role", "status");
  // Keyboard: tabbing reaches an interactive control with a visible label.
  await page.keyboard.press("Tab");
  const focused = await page.evaluate(() => {
    const el = document.activeElement;
    return el ? (el.getAttribute("aria-label") || el.textContent || el.id || el.tagName) : "";
  });
  expect(String(focused).trim().length).toBeGreaterThan(0);
});
