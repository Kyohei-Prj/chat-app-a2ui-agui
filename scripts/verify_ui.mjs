import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const BASE = process.argv[2] ?? "http://localhost:5173";
const OUT = "/tmp/opencode/ui-evidence";
mkdirSync(OUT, { recursive: true });

const failures = [];
function check(ok, label, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}: ${label}${detail ? ` (${detail})` : ""}`);
  if (!ok) failures.push(label);
}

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
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  return false;
}

async function waitRunFinished() {
  const started = await pollUntil(() => stopButton.isVisible(), 15_000);
  if (!started) return false;
  return await pollUntil(async () => !(await stopButton.isVisible()), 180_000);
}

try {
  // 1. load app, 2. new chat
  await page.goto(BASE);
  await page.getByRole("button", { name: "+ New" }).click();
  check(true, "app loaded and new chat created");

  // 3-5. message -> agent -> A2UI question surface renders, surviving a mid-stream reload
  await sendChat("realtime通信方式を決めたい。ask_choiceツールでSSEとWebSocketの2択を尋ねてください。");
  check(await pollUntil(() => stopButton.isVisible(), 30_000), "run observable as running");
  await page.reload();
  await page.waitForSelector(".a2ui-surface", { timeout: 180_000 });
  check(
    await pollUntil(async () => !(await stopButton.isVisible()), 60_000),
    "run state converges after mid-stream reload",
  );
  const radios = page.locator(".a2ui-surface input[type=radio]");
  check((await radios.count()) === 2, "ChoicePicker rendered 2 radio options");
  await page.screenshot({ path: `${OUT}/01-question.png` });

  // 6-7. select option, submit: card collapses to an answered summary plus a user bubble
  await radios.nth(0).check();
  await page.locator(".a2ui-surface button", { hasText: "Submit" }).click();
  check(await waitRunFinished(), "resume run reached terminal state");
  await page.waitForSelector(".answered-card", { timeout: 30_000 });
  check((await page.locator(".a2ui-surface").count()) === 0, "interactive card removed after answer");
  const chosenText = await page.locator(".answered-card li", { hasText: "✓" }).first().textContent();
  check((chosenText ?? "").includes("✓"), "answered card marks the chosen option", (chosenText ?? "").trim());
  const chosenLabel = (chosenText ?? "").replace("✓", "").trim();
  const answerBubbles = await page.locator(".bg-blue-600").allTextContents();
  check(
    answerBubbles.some((t) => t.trim() === chosenLabel),
    "user answer bubble shows the chosen label",
    chosenLabel,
  );
  const assistantTexts = await page.locator(".bg-zinc-800").allTextContents();
  check(assistantTexts.some((t) => t.trim().length > 0), "resumed run produced assistant text");
  await page.screenshot({ path: `${OUT}/02-answered.png` });

  // 8-9. artifact generation opens the pane
  await sendChat("今の決定をmarkdownの設計メモとしてcreate_artifactツールで保存してください。");
  await page.waitForSelector(".artifact-pane .markdown-body", { timeout: 180_000 });
  check(await waitRunFinished(), "artifact run reached terminal state");
  const artifactText = await page.locator(".artifact-pane .markdown-body").first().textContent();
  check((artifactText ?? "").trim().length > 0, "artifact pane shows markdown content");
  await page.screenshot({ path: `${OUT}/03-artifact.png` });

  // 10-13. reload restores the answered summary, the answer bubble, and the artifact
  await page.reload();
  await page.waitForSelector(".answered-card", { timeout: 30_000 });
  const restoredChosen = await page.locator(".answered-card li", { hasText: "✓" }).first().textContent();
  check((restoredChosen ?? "").includes(chosenLabel), "answered card keeps the choice after reload");
  await page.waitForSelector(".artifact-pane .markdown-body", { timeout: 30_000 });
  const userBubbles = await page.locator(".bg-blue-600").allTextContents();
  check(
    userBubbles.some((t) => t.includes("realtime通信方式")),
    "chat history restored after reload",
  );
  check(
    userBubbles.some((t) => t.trim() === chosenLabel),
    "answer bubble restored after reload",
  );
  await page.screenshot({ path: `${OUT}/04-restored.png` });
} catch (error) {
  check(false, "scenario completed without exception", String(error).slice(0, 200));
  await page.screenshot({ path: `${OUT}/failure.png` }).catch(() => {});
} finally {
  await browser.close();
}

console.log();
if (failures.length > 0) {
  console.log(`${failures.length} check(s) failed:`, failures);
  process.exit(1);
}
console.log("all UI checks passed");
