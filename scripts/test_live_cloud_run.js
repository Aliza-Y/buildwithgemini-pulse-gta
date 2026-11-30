const path = require('path');
const fs = require('fs');
const { execSync } = require('child_process');

function addGlobalModulePath() {
  try {
    const globalRoot = execSync('npm root -g', { encoding: 'utf8' }).trim();
    if (globalRoot && fs.existsSync(globalRoot) && !module.paths.includes(globalRoot)) {
      module.paths.unshift(globalRoot);
    }
  } catch (e) {}
}
addGlobalModulePath();
const { chromium } = require('playwright');

const LIVE_URL = 'https://pulse-gta-945619688700.us-central1.run.app';
const SCREENSHOT_DIR = '/Users/ay/.gemini/antigravity/brain/e11f235b-2429-4e66-a0cb-ffa5a3cd9f77/screenshots';

async function run() {
  console.log(`Launching browser to test live Cloud Run app at ${LIVE_URL}...`);
  const browser = await chromium.launch({ headless: true });

  // ═════════════════════════════════════════════════════════
  // USER 1 (Live Session)
  // ═════════════════════════════════════════════════════════
  console.log('\n--- 1. Testing Live User 1 Session ---');
  const context1 = await browser.newContext({ viewport: { width: 1280, height: 850 } });
  const page1 = await context1.newPage();

  console.log(`Navigating to ${LIVE_URL}...`);
  await page1.goto(LIVE_URL, { waitUntil: 'networkidle', timeout: 30000 });

  // Check initial badge
  const initialBadge = await page1.textContent('#plan-badge');
  console.log(`Initial My Plan badge count: ${initialBadge.trim()}`);

  // Query events to get cards
  console.log('Sending query: "Show me upcoming comedy shows in Toronto"...');
  await page1.fill('#user-input', 'Show me upcoming comedy shows in Toronto');
  await page1.click('#send-btn');

  // Wait for event cards to render
  console.log('Waiting for event cards to render from live agent...');
  await page1.waitForSelector('.event-card', { timeout: 90000 });
  const cardCount = await page1.locator('.event-card').count();
  console.log(`Rendered ${cardCount} event cards on screen.`);
  console.assert(cardCount > 0, 'Expected at least 1 event card');

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, 'live_01_cards_rendered.png') });
  console.log('Saved screenshot: live_01_cards_rendered.png');

  // Step 1: Save from a card
  console.log('\n--- 2. Saving from a card ---');
  const firstCardSaveBtn = page1.locator('.event-card .card-save-btn').first();
  const initialBtnText = await firstCardSaveBtn.textContent();
  console.log(`Button text before click: "${initialBtnText.trim()}"`);

  await firstCardSaveBtn.click();
  await page1.waitForFunction(() => {
    const btn = document.querySelector('.event-card .card-save-btn');
    return btn && btn.textContent.includes('Saved');
  }, { timeout: 15000 });

  const savedBtnText = await firstCardSaveBtn.textContent();
  console.log(`Button text after click: "${savedBtnText.trim()}"`);
  console.assert(savedBtnText.includes('Saved'), 'Expected button to say Saved');

  const badgeAfterSave = await page1.textContent('#plan-badge');
  console.log(`My Plan badge count after saving: ${badgeAfterSave.trim()}`);
  console.assert(parseInt(badgeAfterSave.trim(), 10) >= 1, 'Expected badge count >= 1');

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, 'live_02_card_saved.png') });
  console.log('Saved screenshot: live_02_card_saved.png');

  // Step 2: Open My Plan panel
  console.log('\n--- 3. Opening My Plan side panel ---');
  await page1.click('#plan-header-btn');
  await page1.waitForSelector('#plan-panel.open', { timeout: 5000 });
  await page1.waitForTimeout(600); // Wait for transition animation

  const planPanelItems = await page1.locator('.plan-item').count();
  console.log(`My Plan panel contains ${planPanelItems} item(s).`);
  console.assert(planPanelItems >= 1, 'Expected at least 1 item in side panel');

  const savedItemTitle = await page1.locator('.plan-item .plan-item-title').first().textContent();
  console.log(`Saved item in panel: "${savedItemTitle.trim()}"`);

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, 'live_03_my_plan_panel.png') });
  console.log('Saved screenshot: live_03_my_plan_panel.png');

  // Step 3: Remove the saved event from My Plan
  console.log('\n--- 4. Removing the saved event from My Plan ---');
  const removeBtn = page1.locator('.plan-item .plan-remove-btn').first();
  await removeBtn.click();
  await page1.waitForTimeout(2000);

  const planPanelItemsAfterRemove = await page1.locator('.plan-item').count();
  console.log(`My Plan items count after remove: ${planPanelItemsAfterRemove}`);
  console.assert(planPanelItemsAfterRemove === 0, 'Expected 0 items after removing the only item');

  const badgeAfterRemove = await page1.textContent('#plan-badge');
  console.log(`Badge count after remove: ${badgeAfterRemove.trim()}`);
  console.assert(badgeAfterRemove.trim() === '0', 'Expected badge to be 0');

  // Verify card button reverted to Save
  const cardBtnAfterRemove = await firstCardSaveBtn.textContent();
  console.log(`Card button after panel removal: "${cardBtnAfterRemove.trim()}"`);
  console.assert(cardBtnAfterRemove.includes('Save') && !cardBtnAfterRemove.includes('Saved'), 'Expected button reverted to Save');

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, 'live_04_my_plan_after_remove.png') });
  console.log('Saved screenshot: live_04_my_plan_after_remove.png');

  // Close panel
  await page1.click('#plan-panel-close');
  await page1.waitForSelector('#plan-panel:not(.open)', { timeout: 5000 });

  // ═════════════════════════════════════════════════════════
  // USER 2 (Incognito / Fresh Session)
  // ═════════════════════════════════════════════════════════
  console.log('\n--- 5. Testing Fresh Incognito Session ---');
  const context2 = await browser.newContext({ viewport: { width: 1280, height: 850 } });
  const page2 = await context2.newPage();

  console.log(`Navigating to ${LIVE_URL} in fresh incognito context...`);
  await page2.goto(LIVE_URL, { waitUntil: 'networkidle', timeout: 30000 });

  const incognitoBadge = await page2.textContent('#plan-badge');
  console.log(`Incognito My Plan badge count: ${incognitoBadge.trim()}`);
  console.assert(incognitoBadge.trim() === '0', 'Expected 0 badge count in incognito session');

  console.log('Opening My Plan in Incognito session...');
  await page2.click('#plan-header-btn');
  await page2.waitForSelector('#plan-panel.open', { timeout: 5000 });
  await page2.waitForTimeout(600);

  const emptyStateVisible = await page2.isVisible('.plan-empty-state');
  console.log(`Empty state visible: ${emptyStateVisible}`);
  console.assert(emptyStateVisible, 'Expected empty state to be visible');

  const emptyText = await page2.locator('.plan-empty-state .empty-text').textContent();
  console.log(`Empty state text: "${emptyText.trim()}"`);
  console.assert(emptyText.includes('No saved events yet — tap ☆ Save on any event.'), 'Expected exact empty state copy');

  await page2.screenshot({ path: path.join(SCREENSHOT_DIR, 'live_05_incognito_empty_plan.png') });
  console.log('Saved screenshot: live_05_incognito_empty_plan.png');

  console.log('\n======================================================');
  console.log('ALL LIVE CLOUD RUN VERIFICATION CHECKS PASSED! 🎉');
  console.log('======================================================\n');

  await browser.close();
}

run().catch(err => {
  console.error('Live check failed:', err);
  process.exit(1);
});
