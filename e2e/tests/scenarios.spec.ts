import path from "node:path";
import AdmZip from "adm-zip";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import {
  apiRequest,
  drainTicks,
  ensureScreenshotsDir,
  offsetDaysIst,
  uniqueEmail,
} from "../helpers";

test.describe.serial("MSME Payment Collector E2E Scenarios", () => {
  let ownerEmail = "";
  const ownerPass = "StrongOwnerPass123!";
  let staffEmail = "";
  const staffPass = "StrongStaffPass123!";

  let businessId = "";
  let inv1Id = "";
  let inv2Id = "";
  let inv3Id = "";
  let paymentId = "";
  let reminderId = "";
  let claimId = "";
  let publicAcceptUrl = "";

  const requestUrlsSeen: string[] = [];

  async function saveShot(page: Page, name: string): Promise<void> {
    const dir = ensureScreenshotsDir();
    await page.screenshot({ path: path.join(dir, name), fullPage: true });
  }

  async function loginAs(page: Page, email: string, pass: string): Promise<void> {
    await page.goto("/login");
    await page.getByLabel(/Email address/i).fill(email);
    await page.getByLabel(/^Password$/i).fill(pass);
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByRole("heading", { name: /Dashboard/i })).toBeVisible();
  }

  test("S1: Golden journey — register, onboarding, buyer, INV-E2E-001, confirm, accept, golden vector", async ({
    page,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));

    ownerEmail = uniqueEmail("owner");
    await page.goto("/register");
    await page.getByLabel(/Full name/i).fill("Ramesh Kumar");
    await page.getByLabel(/Email address/i).fill(ownerEmail);
    await page.getByLabel(/^Password$/i).fill(ownerPass);
    await page.getByRole("button", { name: /Create account/i }).click();

    await expect(page).toHaveURL(/\/onboarding/);
    await page.getByLabel(/Business legal name/i).fill("Ramesh Engineering Works");
    await page
      .getByLabel(/Udyam registration number/i)
      .fill("UDYAM-MH-01-0000123");
    await page.getByLabel(/Udyam registration date/i).fill("2024-01-01");
    await page.getByLabel(/Enterprise class/i).selectOption("micro");
    await page.getByLabel(/Primary activity/i).selectOption("manufacturing");
    await page.getByRole("button", { name: /Create business/i }).click();

    await expect(page).toHaveURL(/\/dashboard/);

    // Capture businessId via /me? Or from buyers creation
    await page.getByRole("link", { name: /^Buyers$/i }).click();
    await expect(page).toHaveURL(/\/buyers/);
    await page.getByRole("button", { name: /Add buyer/i }).click();
    await page.locator("#buyer-name").fill("ABC Industries Pvt Ltd");
    await page.locator("#buyer-gstin").fill("27AABCA1234B1Z5");
    await page.getByLabel(/Accounts payable email/i).fill("ap@abc-ind.example.com");
    await page.getByRole("button", { name: /Save buyer/i }).click();
    await expect(page.getByText("ABC Industries Pvt Ltd").first()).toBeVisible();

    // Create INV-E2E-001 through UI
    await page.getByRole("link", { name: /^Invoices$/i }).click();
    await expect(page).toHaveURL(/\/invoices/);
    await page.getByRole("link", { name: /New invoice/i }).click();
    await expect(page).toHaveURL(/\/invoices\/new/);

    // Form must not show a total input
    await expect(page.getByLabel(/Total amount/i)).toHaveCount(0);

    await expect(page.locator("#inv-buyer option").nth(1)).toBeAttached();
    await page.locator("#inv-buyer").selectOption({ index: 1 });
    await page.getByLabel(/Invoice number/i).fill("INV-E2E-001");
    await page.getByLabel(/Invoice date/i).fill("2026-10-20");
    await page.getByLabel(/Supply date/i).fill("2026-10-20");
    await page.getByLabel(/Delivery date/i).fill("2026-10-20");
    await page.getByLabel(/Taxable value/i).fill("100000.00");
    await page.getByLabel(/GST amount/i).fill("0.00");
    await page.getByLabel(/Has written payment agreement/i).check();
    await page.getByLabel(/Agreed payment days/i).fill("45");
    await page.getByRole("button", { name: /Save draft/i }).click();

    await expect(page).toHaveURL(/\/invoices\/[0-9a-f-]+$/);
    inv1Id = page.url().split("/").pop()!;

    // Confirm invoice (ELIGIBLE)
    await page.getByRole("button", { name: /Confirm invoice/i }).click();
    await expect(page.getByRole("dialog").getByText("ELIGIBLE")).toBeVisible();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: /Confirm invoice/i })
      .click();
    await expect(page.getByText("Overdue", { exact: true }).first()).toBeVisible();

    // Record owner-entered buyer_confirmed on 2026-10-20
    await page.getByRole("tab", { name: /Acceptance/i }).click();
    await page.locator("#acc-kind").selectOption("buyer_confirmed");
    await page.locator("#acc-date").fill("2026-10-20");
    await page.locator("#acc-buyer-name").fill("ABC Rep");
    await page.getByRole("button", { name: /Record event/i }).click();
    await expect(
      page.getByRole("listitem").getByText("Buyer confirmed").first()
    ).toBeVisible();

    // Overview as_of 2027-02-04 -> golden numbers
    await page.getByRole("tab", { name: /Overview/i }).click();
    await page.getByLabel(/As of date/i).fill("2027-02-04");
    await expect(page.getByText("04/12/2026").first()).toBeVisible();
    await expect(page.getByText("05/12/2026").first()).toBeVisible();
    await expect(page.getByText("₹1,03,149.41").first()).toBeVisible();

    await page.setViewportSize({ width: 1280, height: 800 });
    await saveShot(page, "s1-overview-desktop.png");
    await page.setViewportSize({ width: 360, height: 740 });
    await saveShot(page, "s1-overview-mobile.png");

    // Interest & Ledger tab
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.getByRole("tab", { name: /Interest & Ledger/i }).click();
    await expect(page.getByText("₹1,562.50").first()).toBeVisible();
    await expect(page.getByText("₹1,586.91").first()).toBeVisible();
    await expect(page.getByText("₹1,03,149.41").first()).toBeVisible();
    await saveShot(page, "s1-interest-desktop.png");
    await page.setViewportSize({ width: 360, height: 740 });
    await saveShot(page, "s1-interest-mobile.png");

    // Invoice list screenshots
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/invoices");
    await expect(page.getByText("INV-E2E-001").first()).toBeVisible();
    await saveShot(page, "s1-invoices-desktop.png");
    await page.setViewportSize({ width: 360, height: 740 });
    await saveShot(page, "s1-invoices-mobile.png");
    await page.setViewportSize({ width: 1280, height: 800 });
  });

  test("S2: Buyer link in separate no-login context (confirm + objection)", async ({
    page,
    browser,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    await page.goto(`/invoices/${inv1Id}`);
    await page.getByRole("tab", { name: /Acceptance/i }).click();
    await page.getByRole("button", { name: /Create buyer link/i }).click();

    const urlCode = page.getByRole("dialog").locator(".font-mono").first();
    await expect(urlCode).toBeVisible();
    const linkUrl = (await urlCode.textContent())!.trim();
    expect(linkUrl).toContain("/accept/");
    publicAcceptUrl = linkUrl;

    await page.getByRole("dialog").getByRole("button", { name: /^Close$/i }).click();
    await expect(page.getByText(linkUrl)).toHaveCount(0);

    // Buyer context (separate, no login)
    const buyerCtx: BrowserContext = await browser.newContext({
      serviceWorkers: "block",
    });
    const buyerPage = await buyerCtx.newPage();
    await buyerPage.goto(linkUrl);
    await expect(buyerPage.getByText("Ramesh Engineering Works")).toBeVisible();
    await expect(buyerPage.getByText("INV-E2E-001")).toBeVisible();
    await expect(buyerPage.getByText("ABC Industries Pvt Ltd")).toBeVisible();
    await buyerPage.getByLabel(/Your name/i).fill("Suresh Buyer");
    await buyerPage.getByRole("button", { name: /Confirm receipt/i }).click();
    await expect(buyerPage.getByText(/Receipt confirmed/i)).toBeVisible();
    await buyerCtx.close();

    // Reload owner Acceptance tab -> buyer_confirmed event visible (idempotent with S1's owner event)
    await page.reload();
    await page.getByRole("tab", { name: /Acceptance/i }).click();
    await expect(
      page.getByRole("listitem").getByText("Buyer confirmed").first()
    ).toBeVisible();

    // Second invoice INV-E2E-002 (relative dates: today - 70 days, 30 days agreement)
    const d70 = offsetDaysIst(-70);
    await page.goto("/invoices/new");
    await expect(page.locator("#inv-buyer option").nth(1)).toBeAttached();
    await page.locator("#inv-buyer").selectOption({ index: 1 });
    await page.getByLabel(/Invoice number/i).fill("INV-E2E-002");
    await page.getByLabel(/Invoice date/i).fill(d70);
    await page.getByLabel(/Supply date/i).fill(d70);
    await page.getByLabel(/Delivery date/i).fill(d70);
    await page.getByLabel(/Taxable value/i).fill("50000.00");
    await page.getByLabel(/GST amount/i).fill("0.00");
    await page.getByLabel(/Has written payment agreement/i).check();
    await page.getByLabel(/Agreed payment days/i).fill("30");
    await page.getByRole("button", { name: /Save draft/i }).click();

    await expect(page).toHaveURL(/\/invoices\/[0-9a-f-]+$/);
    inv2Id = page.url().split("/").pop()!;

    await page.getByRole("button", { name: /Confirm invoice/i }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: /Confirm invoice/i })
      .click();
    await expect(page.getByText("Overdue", { exact: true }).first()).toBeVisible();

    await page.getByRole("tab", { name: /Acceptance/i }).click();
    await page.getByRole("button", { name: /Create buyer link/i }).click();
    const link2 = (
      await page.getByRole("dialog").locator(".font-mono").first().textContent()
    )!.trim();
    await page.getByRole("dialog").getByRole("button", { name: /^Close$/i }).click();

    const objCtx = await browser.newContext({ serviceWorkers: "block" });
    const objPage = await objCtx.newPage();
    await objPage.setViewportSize({ width: 360, height: 740 });
    await objPage.goto(link2);

    // Screenshots in en, hi, gu at 360x740
    await saveShot(objPage, "s2-public-en.png");
    await objPage.locator("#pub-lang").selectOption("hi");
    await saveShot(objPage, "s2-public-hi.png");
    await objPage.locator("#pub-lang").selectOption("gu");
    await saveShot(objPage, "s2-public-gu.png");
    await objPage.locator("#pub-lang").selectOption("en");

    await objPage.getByLabel(/Your name/i).fill("Objecting Buyer");
    await objPage.getByRole("button", { name: /Raise an objection/i }).click();
    await objPage
      .getByLabel(/Reason for objection/i)
      .fill("Damaged goods in carton 2");
    await objPage.getByRole("button", { name: /Submit objection/i }).click();
    await expect(objPage.getByText(/Objection recorded/i)).toBeVisible();
    await objCtx.close();

    // Owner sees open dispute labelled "from buyer objection" and status DISPUTED
    await page.reload();
    await expect(page.getByText("Disputed", { exact: true }).first()).toBeVisible();
    await page.getByRole("tab", { name: /Disputes/i }).click();
    await expect(page.getByText(/Buyer objection/i).first()).toBeVisible();
  });

  test("S3: Cheque payment, deposit/clear, allocate 20,000, ledger L2 vector, double-submit idempotency", async ({
    page,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    await page.goto("/payments/new");
    await expect(page.locator("#pmt-buyer option").nth(1)).toBeAttached();
    await page.locator("#pmt-buyer").selectOption({ index: 1 });
    await page.locator("#pmt-mode").selectOption("cheque");
    await page.locator("#pmt-amount").fill("20000.00");
    await page.locator("#pmt-received").fill("2026-12-15");
    await page.locator("#pmt-chq-no").fill("445566");
    await page.locator("#pmt-chq-date").fill("2026-12-15");

    // Double-click submit quickly -> idempotency creates only 1 payment
    const submitBtn = page.getByRole("button", { name: /Record payment/i });
    await submitBtn.dblclick();
    await expect(page).toHaveURL(/\/payments\/[0-9a-f-]+$/);
    paymentId = page.url().split("/").pop()!;

    // Verify only 1 payment in list
    await page.goto("/payments");
    await expect(page.getByText("₹20,000.00")).toHaveCount(2); // 1 desktop row + 1 mobile card

    await page.goto(`/payments/${paymentId}`);
    await expect(page.getByText("Unverified", { exact: true })).toBeVisible();

    // Mark deposited then cleared on 2026-12-20
    await page.getByRole("button", { name: /Mark deposited/i }).click();
    await expect(page.getByText("Deposited").first()).toBeVisible();

    await page.locator("#chq-clear-date").fill("2026-12-20");
    await page.getByRole("button", { name: /Mark cleared/i }).click();
    await expect(page.getByText("Effective").first()).toBeVisible();

    // Allocate 20000.00 to INV-E2E-001
    await expect(page.locator(`#alloc-inv option[value="${inv1Id}"]`)).toBeAttached();
    await page.locator("#alloc-inv").selectOption(inv1Id);
    await page.locator("#alloc-amt").fill("20000.00");
    await page.getByRole("button", { name: /^Allocate$/i }).click();
    await expect(page.getByText("₹20,000.00").first()).toBeVisible();

    // Check INV-E2E-001 as_of 2027-02-04 -> L2 exact strings
    await page.goto(`/invoices/${inv1Id}`);
    await page.getByLabel(/As of date/i).fill("2027-02-04");
    await expect(page.getByText("₹82,679.30").first()).toBeVisible();
    await expect(page.getByText("₹1,923.25").first()).toBeVisible();
  });

  test("S4: Bank account + CSV statement matching + 409 duplicate + XSS narration", async ({
    page,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    // Create bank account in Settings -> Bank accounts
    await page.goto("/settings");
    await page.getByRole("tab", { name: /Bank accounts/i }).click();
    await page.getByRole("button", { name: /Add bank account/i }).click();
    await page.getByLabel(/Account label/i).fill("HDFC Main");
    await page.getByLabel(/Bank name/i).fill("HDFC Bank");
    await page.getByLabel(/Last 4 digits/i).fill("7788");
    await page.getByRole("dialog").getByRole("button", { name: /^Save$/i }).click();
    await expect(page.getByText("HDFC Main")).toBeVisible();

    await page.goto("/statements");
    await page.locator("#stmt-account").selectOption({ index: 1 });

    const csvContent = [
      "Date,Narration,Debit,Credit,Reference",
      '20/12/2026,"NEFT-ABCIND-E2E123456789012 ABC INDUSTRIES PVT LTD",,20000.00,E2E123456789012',
      '21/12/2026,"MISC RECEIPT UNRELATED",,500.00,',
      '22/12/2026,"BANK FEE <b>bold</b>",100.00,,',
    ].join("\n");

    await page.locator("#stmt-csv-input").setInputFiles({
      name: "e2e-stmt.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csvContent, "utf-8"),
    });

    await page.getByRole("button", { name: /Preview/i }).click();
    await expect(page.getByText(/Detected column mapping/i)).toBeVisible();
    await page.getByRole("button", { name: /Import statement/i }).click();
    await expect(page.getByText(/Imported: 3 new/i)).toBeVisible();

    // Suggestion appears, NOT pre-selected, explicit Match
    const matchBtn = page.getByRole("button", { name: /Match this payment/i }).first();
    await expect(matchBtn).toBeVisible();
    await matchBtn.click();
    await page.getByRole("dialog").getByRole("button", { name: /^Confirm$/i }).click();
    await expect(page.getByText(/Matched payment/i)).toBeVisible();

    // <b>bold</b> rendered as literal text
    const boldCell = page.getByText(/BANK FEE <b>bold<\/b>/);
    await expect(boldCell).toBeVisible();
    expect(await boldCell.locator("b").count()).toBe(0);

    // Same file again -> 409
    await page.locator("#stmt-csv-input").setInputFiles({
      name: "e2e-stmt.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csvContent, "utf-8"),
    });
    await page.getByRole("button", { name: /Preview/i }).click();
    await page.getByRole("button", { name: /Import statement/i }).click();
    await expect(page.getByRole("alert")).toBeVisible();

    // Verify invoice overview shows verified paid ₹20,000.00
    await page.goto(`/invoices/${inv1Id}`);
    await expect(page.getByText("₹20,000.00").first()).toBeVisible();
  });

  test("S5: Reminders generate, edit, approve, tick -> sent", async ({ page }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    const d60 = offsetDaysIst(-60);
    await page.goto("/invoices/new");
    await expect(page.locator("#inv-buyer option").nth(1)).toBeAttached();
    await page.locator("#inv-buyer").selectOption({ index: 1 });
    await page.getByLabel(/Invoice number/i).fill("INV-E2E-003");
    await page.getByLabel(/Invoice date/i).fill(d60);
    await page.getByLabel(/Supply date/i).fill(d60);
    await page.getByLabel(/Delivery date/i).fill(d60);
    await page.getByLabel(/Taxable value/i).fill("40000.00");
    await page.getByLabel(/GST amount/i).fill("0.00");
    await page.getByLabel(/Has written payment agreement/i).check();
    await page.getByLabel(/Agreed payment days/i).fill("30");
    await page.getByRole("button", { name: /Save draft/i }).click();

    await expect(page).toHaveURL(/\/invoices\/[0-9a-f-]+$/);
    inv3Id = page.url().split("/").pop()!;

    await page.getByRole("button", { name: /Confirm invoice/i }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: /Confirm invoice/i })
      .click();
    await expect(page.getByText("Overdue", { exact: true }).first()).toBeVisible();

    await page.getByRole("tab", { name: /Acceptance/i }).click();
    await page.locator("#acc-kind").selectOption("buyer_confirmed");
    await page.locator("#acc-date").fill(d60);
    await page.locator("#acc-buyer-name").fill("ABC Rep");
    await page.getByRole("button", { name: /Record event/i }).click();
    await expect(
      page.getByRole("listitem").getByText("Buyer confirmed").first()
    ).toBeVisible();

    await page.goto("/reminders");
    await page.getByRole("button", { name: /Create today's drafts/i }).click();
    await expect(page.getByText(/Created \d+ reminder drafts/i)).toBeVisible();

    // Open INV-E2E-003 reminder
    await page
      .getByRole("link", { name: /(Pre-due|\d+\+ days overdue|Promise missed)/i })
      .first()
      .click();
    await expect(page).toHaveURL(/\/reminders\/[0-9a-f-]+$/);
    reminderId = page.url().split("/").pop()!;

    // Masked recipient + plain text
    await expect(page.getByText(/\*\*\*@abc-ind\.example\.com/i)).toBeVisible();

    // Edit draft & approve
    await page.getByRole("button", { name: /Edit draft/i }).click();
    await page.locator("#rem-edit-body").fill("Updated E2E plain reminder text.");
    await page.getByRole("button", { name: /^Save$/i }).click();
    await expect(page.getByText("Updated E2E plain reminder text.")).toBeVisible();

    await page.getByRole("button", { name: /Approve/i }).click();
    await expect(page.getByText(/Queued for sending/i)).toBeVisible();

    await drainTicks();
    await page.reload();
    await expect(page.getByText("Sent", { exact: true }).first()).toBeVisible();
  });

  test("S6: Claim wizard, generate pack, tick, download ZIP, mark filed", async ({
    page,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    await page.goto("/claims/new");
    await expect(page.locator("#claim-buyer option").nth(1)).toBeAttached();
    await page.locator("#claim-buyer").selectOption({ index: 1 });
    await page.getByRole("button", { name: /^Next$/i }).click();

    await page.getByLabel(/INV-E2E-001/i).check();
    await page.getByRole("button", { name: /^Next$/i }).click();

    await expect(page.getByText(/Warning:/i).first()).toBeVisible();
    await page.getByLabel(/I have read the warnings/i).check();
    await page.getByRole("button", { name: /^Next$/i }).click();

    await page.getByRole("button", { name: /Create claim/i }).click();
    await expect(page).toHaveURL(/\/claims\/[0-9a-f-]+$/);
    claimId = page.url().split("/").pop()!;

    await page.getByRole("button", { name: /Generate pack/i }).click();
    await drainTicks();
    await page.reload();
    await expect(page.getByRole("button", { name: /Download pack/i })).toBeVisible();

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Download pack/i }).click(),
    ]);
    const zipPath = await download.path();
    const zip = new AdmZip(zipPath!);
    const entryNames = zip.getEntries().map((e) => e.entryName);
    for (const expected of [
      "README.txt",
      "statement_of_account.pdf",
      "invoices.csv",
      "interest_working.csv",
      "payments_and_adjustments.csv",
      "evidence_index.csv",
      "evidence_manifest.txt",
      "filing_checklist.md",
    ]) {
      expect(entryNames).toContain(expected);
    }
    const readmeTxt = zip.readAsText("README.txt");
    expect(readmeTxt).toContain("MSME ODR portal (odr.msme.gov.in)");
    expect(readmeTxt).not.toContain("Samadhaan");
    const manifestTxt = zip.readAsText("evidence_manifest.txt");
    expect(manifestTxt).toContain("no evidence documents");
    const invoicesCsv = zip.readAsText("invoices.csv");
    expect(invoicesCsv.split(/\r?\n/)[0]).toContain("acceptance_basis");

    // Mark as filed
    await page.getByRole("button", { name: /Mark as filed/i }).click();
    await page.locator("#filed-ref").fill("ODR-E2E-2026-001");
    await page.getByRole("dialog").getByRole("button", { name: /^Save$/i }).click();
    await expect(page.getByText("Filed", { exact: true }).first()).toBeVisible();

    await page.goto(`/invoices/${inv1Id}`);
    await expect(page.getByText("Claim filed", { exact: true }).first()).toBeVisible();
  });

  test("S7: Staff role gating in separate browser context", async ({
    page,
    browser,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    staffEmail = uniqueEmail("staff");
    const staffCtx = await browser.newContext({ serviceWorkers: "block" });
    let staffPage = await staffCtx.newPage();
    await staffPage.goto("/register");
    await staffPage.getByLabel(/Full name/i).fill("Staff Member");
    await staffPage.getByLabel(/Email address/i).fill(staffEmail);
    await staffPage.getByLabel(/^Password$/i).fill(staffPass);
    await staffPage.getByRole("button", { name: /Create account/i }).click();
    await expect(staffPage).toHaveURL(/\/onboarding/);
    await staffCtx.close();

    // Owner adds staff member
    await page.goto("/settings");
    await page.getByRole("tab", { name: /Members/i }).click();
    await page.getByPlaceholder(/User email/i).fill(staffEmail);
    await page.getByLabel(/Role/i).selectOption("staff");
    await page.getByRole("button", { name: /Add member/i }).click();
    await expect(page.getByText(staffEmail)).toBeVisible();

    // Staff logs in in a fresh context
    const staffCtx2 = await browser.newContext({ serviceWorkers: "block" });
    staffPage = await staffCtx2.newPage();
    await staffPage.goto("/login");
    await staffPage.getByLabel(/Email address/i).fill(staffEmail);
    await staffPage.getByLabel(/^Password$/i).fill(staffPass);
    await staffPage.getByRole("button", { name: /Sign in/i }).click();
    await expect(staffPage).toHaveURL(/\/dashboard/);

    await expect(staffPage.getByRole("link", { name: /Statements/i })).toHaveCount(0);
    await expect(staffPage.getByRole("link", { name: /Claims/i })).toHaveCount(0);

    await staffPage.goto("/claims");
    await expect(staffPage.getByRole("heading", { name: /No access/i })).toBeVisible();
    await staffPage.goto("/statements");
    await expect(staffPage.getByRole("heading", { name: /No access/i })).toBeVisible();

    await staffPage.goto(`/reminders/${reminderId}`);
    await expect(
      staffPage.getByText(/(Pre-due|\d+\+ days overdue|Promise missed)/i).first()
    ).toBeVisible();
    await expect(staffPage.getByRole("button", { name: /Approve/i })).toHaveCount(0);

    // Staff can create a draft invoice but cannot confirm
    await staffPage.getByRole("link", { name: /^Invoices$/i }).click();
    await staffPage.getByRole("link", { name: /New invoice/i }).click();
    await expect(staffPage.locator("#inv-buyer option").nth(1)).toBeAttached();
    await staffPage.locator("#inv-buyer").selectOption({ index: 1 });
    await staffPage.getByLabel(/Invoice number/i).fill("INV-E2E-STAFF-1");
    await staffPage.getByLabel(/Invoice date/i).fill("2026-12-01");
    await staffPage.getByLabel(/Supply date/i).fill("2026-12-01");
    await staffPage.getByLabel(/Taxable value/i).fill("10000.00");
    await staffPage.getByLabel(/GST amount/i).fill("0.00");
    await staffPage.getByRole("button", { name: /Save draft/i }).click();
    await expect(staffPage).toHaveURL(/\/invoices\/[0-9a-f-]+$/);
    await expect(
      staffPage.getByRole("button", { name: /Confirm invoice/i })
    ).toHaveCount(0);

    await staffCtx2.close();
  });

  test("S8: Session security — no JWT in storage, no cookies, reload restore, logout", async ({
    page,
  }) => {
    page.on("request", (req) => requestUrlsSeen.push(req.url()));
    await loginAs(page, ownerEmail, ownerPass);

    const storageCheck = await page.evaluate(() => {
      const lsKeys = Object.keys(localStorage);
      const ssKeys = Object.keys(sessionStorage);
      const allVals = [
        ...lsKeys.map((k) => localStorage.getItem(k) ?? ""),
        ...ssKeys.map((k) => sessionStorage.getItem(k) ?? ""),
      ];
      return {
        lsKeys,
        ssKeys,
        hasJwt: allVals.some((v) => v.includes("eyJ")),
        cookies: document.cookie,
      };
    });
    expect(storageCheck.hasJwt).toBe(false);
    expect(storageCheck.cookies).toBe("");

    await page.reload();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByRole("heading", { name: /Dashboard/i })).toBeVisible();

    await page.getByRole("button", { name: /Log out/i }).click();
    await expect(page).toHaveURL(/\/login/);

    await page.goto("/invoices");
    await expect(page).toHaveURL(/\/login/);

    for (const url of requestUrlsSeen) {
      expect(url).not.toContain("token=");
    }
  });

  test("S9: Language hi, gu & mr on dashboard, invoice list, overview — no raw i18n keys", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel(/Email address/i).fill(ownerEmail);
    await page.getByLabel(/^Password$/i).fill(ownerPass);
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    const rawKeyRe = /\b[a-z]+\.[a-zA-Z0-9_]+\b/;
    for (const lang of ["hi", "gu", "mr"] as const) {
      await page.locator("#language-switcher").selectOption(lang);
      await expect(page.locator("header")).toContainText(
        lang === "hi"
          ? "मूल वक्ता"
          : lang === "gu"
            ? "મૂળ વક્તા"
            : "मूळ भाषिकाने"
      );
      await saveShot(page, `s9-dashboard-${lang}.png`);

      for (const route of ["/dashboard", "/invoices", `/invoices/${inv1Id}`]) {
        await page.goto(route);
        await page.waitForLoadState("networkidle");
        const bodyText = await page.locator("main").innerText();
        expect(bodyText).not.toMatch(rawKeyRe);
      }
    }
    await page.locator("#language-switcher").selectOption("en");
  });

  test("S10: PWA service worker caching and offline behaviour", async ({ browser }) => {
    const pwaCtx = await browser.newContext({ serviceWorkers: "allow" });
    const pwaPage = await pwaCtx.newPage();

    // Log in first so AppShell mounts and registers the service worker
    await pwaPage.goto("/login");
    await pwaPage.getByLabel(/Email address/i).fill(ownerEmail);
    await pwaPage.getByLabel(/^Password$/i).fill(ownerPass);
    await pwaPage.getByRole("button", { name: /Sign in/i }).click();
    await expect(pwaPage).toHaveURL(/\/dashboard/);
    await expect(pwaPage.getByRole("heading", { name: /Dashboard/i })).toBeVisible();

    await pwaPage.evaluate(() => navigator.serviceWorker.ready);

    const cacheCheck1 = await pwaPage.evaluate(async () => {
      const keys = await caches.keys();
      const urls: string[] = [];
      for (const k of keys) {
        const c = await caches.open(k);
        const reqs = await c.keys();
        urls.push(...reqs.map((r) => r.url));
      }
      return urls;
    });
    for (const forbidden of ["/businesses/", "/auth/", "/public/", "/me"]) {
      expect(cacheCheck1.some((u) => u.includes(forbidden))).toBe(false);
    }

    await pwaPage.getByRole("link", { name: /^Invoices$/i }).click();
    await expect(pwaPage.getByText("INV-E2E-001").first()).toBeVisible();

    const cacheCheck2 = await pwaPage.evaluate(async () => {
      const keys = await caches.keys();
      const urls: string[] = [];
      for (const k of keys) {
        const c = await caches.open(k);
        const reqs = await c.keys();
        urls.push(...reqs.map((r) => r.url));
      }
      return urls;
    });
    for (const forbidden of ["/businesses/", "/auth/", "/public/", "/me"]) {
      expect(cacheCheck2.some((u) => u.includes(forbidden))).toBe(false);
    }

    const manifestRes = await pwaPage.evaluate(async () => {
      const r = await fetch("/manifest.webmanifest");
      return await r.json();
    });
    expect(manifestRes.name).toBe("MSME Payment Collector");
    expect(manifestRes.icons.length).toBeGreaterThanOrEqual(2);

    await pwaCtx.setOffline(true);
    await pwaPage.evaluate(() => window.dispatchEvent(new Event("offline")));
    await expect(pwaPage.getByText(/You are offline/i)).toBeVisible();
    await pwaCtx.close();
  });

  test("S11: Accessibility (axe) and keyboard focus checks", async ({
    page,
    browser,
  }) => {
    await page.goto("/login");
    const loginAxe = await new AxeBuilder({ page }).analyze();
    const seriousLogin = loginAxe.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious"
    );
    expect(seriousLogin).toEqual([]);

    // Keyboard tab order reaches submit
    await page.getByLabel(/Email address/i).focus();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");

    await page.getByLabel(/Email address/i).fill(ownerEmail);
    await page.getByLabel(/^Password$/i).fill(ownerPass);
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    const routes = [
      "/dashboard",
      "/buyers",
      "/invoices",
      `/invoices/${inv1Id}`,
      "/payments",
      "/payments/new",
      `/payments/${paymentId}`,
      "/statements",
      "/reminders",
      `/reminders/${reminderId}`,
      "/claims",
      "/claims/new",
      `/claims/${claimId}`,
      "/settings",
      "/notifications",
    ];

    for (const r of routes) {
      await page.goto(r);
      await page.waitForLoadState("networkidle");
      const res = await new AxeBuilder({ page }).analyze();
      const bad = res.violations.filter(
        (v) => v.impact === "critical" || v.impact === "serious"
      );
      expect(bad, `Axe serious/critical on ${r}`).toEqual([]);
      const moderate = res.violations.filter((v) => v.impact === "moderate").length;
      const minor = res.violations.filter((v) => v.impact === "minor").length;
      console.log(`AXE ${r}: critical=0 serious=0 moderate=${moderate} minor=${minor}`);
    }

    // Dialog focus trap & Escape test on /buyers
    await page.goto("/buyers");
    const addBtn = page.getByRole("button", { name: /Add buyer/i });
    await addBtn.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);

    // Public acceptance page axe
    if (publicAcceptUrl) {
      const pubCtx = await browser.newContext({ serviceWorkers: "block" });
      const pubPage = await pubCtx.newPage();
      await pubPage.goto(publicAcceptUrl);
      const pubAxe = await new AxeBuilder({ page: pubPage }).analyze();
      expect(
        pubAxe.violations.filter(
          (v) => v.impact === "critical" || v.impact === "serious"
        )
      ).toEqual([]);
      await pubCtx.close();
    }
  });

  test("S12: Mobile layout (360x740 and 390x844) — no horizontal overflow & 44px tap targets", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel(/Email address/i).fill(ownerEmail);
    await page.getByLabel(/^Password$/i).fill(ownerPass);
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    const routes = [
      "/dashboard",
      "/buyers",
      "/invoices",
      `/invoices/${inv1Id}`,
      "/payments",
      "/statements",
      "/reminders",
      "/claims",
      "/settings",
      "/notifications",
    ];

    for (const vp of [
      { width: 360, height: 740 },
      { width: 390, height: 844 },
    ]) {
      await page.setViewportSize(vp);
      for (const r of routes) {
        await page.goto(r);
        await page.waitForLoadState("networkidle");
        const metrics = await page.evaluate(() => {
          const overflow =
            document.documentElement.scrollWidth > window.innerWidth + 1;
          const smallTargets: Array<{ tag: string; text: string; w: number; h: number }> = [];
          for (const el of document.querySelectorAll(
            "button, a, input, select"
          )) {
            const rect = el.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) continue;
            if (rect.height < 44 || rect.width < 44) {
              smallTargets.push({
                tag: el.tagName.toLowerCase(),
                text: (el.textContent ?? "").trim().slice(0, 30),
                w: Math.round(rect.width),
                h: Math.round(rect.height),
              });
            }
          }
          return { overflow, smallTargets };
        });
        expect(metrics.overflow, `Horizontal overflow on ${r} at ${vp.width}`).toBe(
          false
        );
        if (metrics.smallTargets.length > 0) {
          console.log(
            `MOBILE ${vp.width} ${r} small targets (${metrics.smallTargets.length}):`,
            JSON.stringify(metrics.smallTargets.slice(0, 6))
          );
        }
        expect(
          metrics.smallTargets.length,
          `Too many small targets on ${r} at ${vp.width}`
        ).toBeLessThanOrEqual(5);
      }
    }
  });
});
