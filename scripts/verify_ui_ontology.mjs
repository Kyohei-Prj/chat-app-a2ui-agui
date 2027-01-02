// Ontology gate UI verification (S-005): the ambiguity gate renders a ChoicePicker
// surface in the browser; answering it resumes the pipeline to a turtle artifact.
// Modeled on scripts/verify_ui.mjs. Usage: node verify_ui_ontology.mjs [base_url]

import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const BASE = process.argv[2] ?? "http://localhost:5173";
const OUT = "/tmp/opencode/ui-evidence";
mkdirSync(OUT, { recursive: true });

// Gate-triggering business text, verbatim from scripts/verify_gate.py (99 chars).
const GATE_TEXT =
  "出張申請の承認ルール：従業員は出張申請を出張システムに提出する。" +
  "部門管理者は出張申請を承認または却下する。却下された出張申請は修正して再提出できる。" +
  "同じ出張申請を同時に複数提出することは可能である。";

const MAX_ATTEMPTS = 3;
const GATE_WAIT_MS = 15 * 60_000;
const RESUME_TIMEOUT_MS = 25 * 60_000;

const failures = [];
function check(name, ok, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}: ${name}${detail ? ` (${detail})` : ""}`);
  if (!ok) failures.push(name);
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("pageerror", (err) => console.log("PAGE ERROR:", String(err).slice(0, 200)));

const sendButton = page.getByRole("button", { name: "Send" });
const input = page.getByPlaceholder(/メッセージを入力/);
const stopButton = page.getByRole("button", { name: "Stop" });

async function sendChat(text) {
  await input.fill(text);
  await sendButton.click();
}

async function pollUntil(predicate, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await predicate()) return true;
    await sleep(300);
  }
  return false;
}

async function waitRunFinished(timeoutMs) {
  if (!(await pollUntil(() => stopButton.isVisible(), 30_000))) return false;
  return await pollUntil(async () => !(await stopButton.isVisible()), timeoutMs);
}

// Surface is checked before Stop-hidden so a gate pause is never misread as terminal.
async function gateOrTerminal(deadlineMs) {
  if (!(await pollUntil(() => stopButton.isVisible(), 30_000))) return "not-started";
  const deadline = Date.now() + deadlineMs;
  while (Date.now() < deadline) {
    if (await page.locator(".a2ui-surface").count()) return "surface";
    if (!(await stopButton.isVisible())) return "terminal";
    await sleep(500);
  }
  return "timeout";
}

try {
  await page.goto(BASE);
  check("app loaded", true);

  let gateFired = false;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS && !gateFired; attempt++) {
    await page.getByRole("button", { name: "+ New" }).click();
    await sendChat(GATE_TEXT);
    const outcome = await gateOrTerminal(GATE_WAIT_MS);
    if (outcome === "surface") gateFired = true;
    else console.log(`attempt ${attempt}: run ${outcome} without surface; retrying`);
  }
  check(`gate fired within ${MAX_ATTEMPTS} attempts`, gateFired);

  if (gateFired) {
    check("gate run paused", await pollUntil(async () => !(await stopButton.isVisible()), 120_000));
    const radios = page.locator(".a2ui-surface input[type=radio]");
    check("gate surface rendered >=2 radio options", (await radios.count()) >= 2);
    await page.screenshot({ path: `${OUT}/ontology-gate.png` });
    await radios.nth(0).check();
    await page.locator(".a2ui-surface button", { hasText: "Submit" }).click();
    check("resumed pipeline run reached terminal state", await waitRunFinished(RESUME_TIMEOUT_MS));

    await page.waitForSelector(".artifact-pane pre code", { timeout: 120_000 });
    check("artifact pane visible", await page.locator(".artifact-pane").isVisible());
    const paneText = (await page.locator(".artifact-pane").first().textContent()) ?? "";
    check("artifact pane mentions turtle", paneText.toLowerCase().includes("turtle"));
    const turtle = (await page.locator(".artifact-pane pre code").first().textContent()) ?? "";
    check("turtle source binds ex: prefix", turtle.includes("ex:"), turtle.slice(0, 60));
    await page.screenshot({ path: `${OUT}/ontology-artifact.png` });
  }
} catch (error) {
  check("scenario completed without exception", false, String(error).slice(0, 200));
  await page.screenshot({ path: `${OUT}/failure.png` }).catch(() => {});
} finally {
  await browser.close();
}

console.log();
if (failures.length > 0) {
  console.log(`${failures.length} check(s) failed:`, failures);
  process.exit(1);
}
console.log("all ontology UI checks passed");