// Drive the real web app (python -m trace_audit.web) in Chromium and save one PNG per frame.
// Usage (inside mcr.microsoft.com/playwright:v1.65.0-noble): node record.cjs <app-url> <frames-dir>
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const [url = 'http://127.0.0.1:8766', outDir = 'frames'] = process.argv.slice(2);

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({ args: ['--font-render-hinting=none'] });
  const page = await browser.newPage({ viewport: { width: 1000, height: 625 }, deviceScaleFactor: 1 });
  const frames = [];

  const shot = async (ms) => {
    const file = `f${String(frames.length).padStart(3, '0')}.png`;
    await page.screenshot({ path: path.join(outDir, file) });
    frames.push({ file, ms });
  };

  const runAudit = async (holdMs) => {
    await page.hover('#run');
    await shot(220);
    await page.click('#run');
    await page.waitForFunction(() => document.querySelector('#summary:not(.stale)'));
    await page.mouse.move(990, 615);
    await shot(holdMs);
  };

  // 1. t04: final answer matches all gold facts, but judge graded citation_id -> evaluator_error
  await page.goto(url + '/#t04');
  await page.waitForFunction(() => document.getElementById('messages').value.length > 0);
  await page.evaluate(() => document.fonts.ready);
  await shot(700);
  await runAudit(3100);

  // 2. Fix judge target to final_answer & verdict to pass -> consistent_pass
  await page.selectOption('#judgeTarget', 'final_answer');
  await shot(350);
  await page.selectOption('#judgeVerdict', 'pass');
  await shot(350);
  await runAudit(2500);

  // 3. t09: judge returned pass, but assistant.tool_calls was dropped -> missed_defect
  await page.selectOption('#pick', 't09');
  await shot(550);
  await runAudit(3200);

  fs.writeFileSync(path.join(outDir, 'frames.json'), JSON.stringify(frames, null, 1));
  const total = frames.reduce((s, f) => s + f.ms, 0);
  console.log(`${frames.length} frames, ${(total / 1000).toFixed(2)} s`);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
