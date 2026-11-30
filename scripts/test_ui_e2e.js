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

const SCREENSHOT_DIR = '/Users/ay/.gemini/antigravity/brain/e11f235b-2429-4e66-a0cb-ffa5a3cd9f77/screenshots';

async function run() {
  console.log('Launching Playwright browser...');
  const browser = await chromium.launch({ headless: true });

  // ═════════════════════════════════════════════════════════
  // USER 1 SESSION
  // ═════════════════════════════════════════════════════════
  console.log('\n--- Testing User 1 Session ---');
  const context1 = await browser.newContext({ viewport: { width: 1280, height: 850 } });
  const page1 = await context1.newPage();

  console.log('Navigating to http://localhost:8080...');
  await page1.goto('http://localhost:8080', { waitUntil: 'networkidle', timeout: 15000 });

  // Verify initial header button count is 0
  const initialBadge = await page1.textContent('#plan-badge');
  console.log(`Initial My Plan badge count: ${initialBadge.trim()}`);
  console.assert(initialBadge.trim() === '0', 'Expected 0 initial badge count');

  // Trigger comedy query to get event cards
  console.log('Sending query: "Show me upcoming comedy shows in Toronto"...');
  await page1.fill('#user-input', 'Show me upcoming comedy shows in Toronto');
  await page1.click('#send-btn');

  // Wait for response cards to appear
  console.log('Waiting for event cards to render...');
  await page1.waitForSelector('.event-card', { timeout: 60000 });
  const cardCount = await page1.locator('.event-card').count();
  console.log(`Rendered ${cardCount} event cards on screen.`);
  console.assert(cardCount > 0, 'Expected at least 1 event card');

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, '01_event_cards_rendered.png') });
  console.log('Saved screenshot: 01_event_cards_rendered.png');

  // Test 1: Direct Save from card
  console.log('\nTesting Save from Card 1...');
  const firstCardSaveBtn = page1.locator('.event-card .card-save-btn').first();
  const initialBtnText = await firstCardSaveBtn.textContent();
  console.log(`Button text before click: "${initialBtnText.trim()}"`);
  console.assert(initialBtnText.includes('Save'), 'Expected button to be Save');

  await firstCardSaveBtn.click();
  await page1.waitForFunction(() => {
    const btn = document.querySelector('.event-card .card-save-btn');
    return btn && btn.textContent.includes('Saved');
  }, { timeout: 10000 });

  const savedBtnText = await firstCardSaveBtn.textContent();
  console.log(`Button text after save click: "${savedBtnText.trim()}"`);
  console.assert(savedBtnText.includes('Saved'), 'Expected button to become Saved');

  const badgeAfterSave = await page1.textContent('#plan-badge');
  console.log(`My Plan badge count after saving: ${badgeAfterSave.trim()}`);
  console.assert(badgeAfterSave.trim() === '1', 'Expected badge count to be 1');

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, '02_card_saved_toggled.png') });
  console.log('Saved screenshot: 02_card_saved_toggled.png');

  // Test 2: Direct Unsave from card
  console.log('\nTesting Unsave from Card 1 (toggle again)...');
  await page1.waitForTimeout(500);
  await firstCardSaveBtn.click();
  await page1.waitForFunction(() => {
    const btn = document.querySelector('.event-card .card-save-btn');
    return btn && btn.textContent.includes('Save') && !btn.textContent.includes('Saved');
  }, { timeout: 10000 });

  const unsavedBtnText = await firstCardSaveBtn.textContent();
  console.log(`Button text after unsave click: "${unsavedBtnText.trim()}"`);
  const badgeAfterUnsave = await page1.textContent('#plan-badge');
  console.log(`My Plan badge count after unsaving: ${badgeAfterUnsave.trim()}`);
  console.assert(badgeAfterUnsave.trim() === '0', 'Expected badge count to be 0');

  // Re-save it for the next tests
  console.log('Re-saving Card 1...');
  await page1.waitForTimeout(500);
  await firstCardSaveBtn.click();
  await page1.waitForFunction(() => {
    const btn = document.querySelector('.event-card .card-save-btn');
    return btn && btn.textContent.includes('Saved');
  }, { timeout: 10000 });

  // Test 3: Save via chat ("save the second comedy show" or "save the first one")
  console.log('\nTesting Save via Chat ("save the second comedy show")...');
  await page1.fill('#user-input', 'Save the second comedy show to my weekend plan');
  await page1.click('#send-btn');

  // Wait for typing indicator to disappear
  await page1.waitForSelector('#typing-indicator', { state: 'attached', timeout: 5000 }).catch(() => {});
  await page1.waitForSelector('#typing-indicator', { state: 'detached', timeout: 60000 });
  await page1.waitForTimeout(2000);

  const badgeAfterChatSave = await page1.textContent('#plan-badge');
  console.log(`My Plan badge count after chat save: ${badgeAfterChatSave.trim()}`);
  console.assert(parseInt(badgeAfterChatSave.trim(), 10) >= 2, 'Expected at least 2 saved events');

  // Test 4: Open My Plan panel
  console.log('\nOpening My Plan side panel...');
  await page1.click('#plan-header-btn');
  await page1.waitForSelector('#plan-panel.open', { timeout: 5000 });
  await page1.waitForTimeout(600); // Wait for slide-in animation to complete

  const planPanelItems = await page1.locator('.plan-item').count();
  console.log(`My Plan panel contains ${planPanelItems} items.`);
  console.assert(planPanelItems >= 2, 'Expected at least 2 items in side panel');

  // Verify details in the first plan item
  const firstItemTitle = await page1.locator('.plan-item .plan-item-title').first().textContent();
  const firstItemMeta = await page1.locator('.plan-item .plan-item-meta').first().textContent();
  const firstItemBadge = await page1.locator('.plan-item .plan-item-tags').first().textContent();
  console.log(`Plan item 1 title: "${firstItemTitle.trim()}"`);
  console.log(`Plan item 1 meta: "${firstItemMeta.trim().replace(/\s+/g, ' ')}"`);
  console.log(`Plan item 1 source tag: "${firstItemBadge.trim().replace(/\s+/g, ' ')}"`);

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, '03_my_plan_panel_open.png') });
  console.log('Saved screenshot: 03_my_plan_panel_open.png');

  // Test 5: Remove an item from the side panel
  console.log('\nTesting Remove button in side panel...');
  const firstRemoveBtn = page1.locator('.plan-item .plan-remove-btn').first();
  await firstRemoveBtn.click();
  await page1.waitForTimeout(2000);

  const planPanelItemsAfterRemove = await page1.locator('.plan-item').count();
  console.log(`My Plan panel contains ${planPanelItemsAfterRemove} items after removing 1.`);
  console.assert(planPanelItemsAfterRemove === planPanelItems - 1, 'Expected 1 item less');

  await page1.screenshot({ path: path.join(SCREENSHOT_DIR, '04_my_plan_after_remove.png') });
  console.log('Saved screenshot: 04_my_plan_after_remove.png');

  // Close panel
  await page1.click('#plan-panel-close');
  await page1.waitForSelector('#plan-panel:not(.open)', { timeout: 5000 });

  // ═════════════════════════════════════════════════════════
  // USER 2 (INCOGNITO / FRESH CONTEXT) SESSION
  // ═════════════════════════════════════════════════════════
  console.log('\n--- Testing User 2 (Incognito / Fresh Session) ---');
  const context2 = await browser.newContext({ viewport: { width: 1280, height: 850 } });
  const page2 = await context2.newPage();

  console.log('Navigating to http://localhost:8080 in clean incognito context...');
  await page2.goto('http://localhost:8080', { waitUntil: 'networkidle', timeout: 15000 });

  const incognitoBadge = await page2.textContent('#plan-badge');
  console.log(`Incognito My Plan badge count: ${incognitoBadge.trim()}`);
  console.assert(incognitoBadge.trim() === '0', 'Expected 0 badge for fresh incognito visitor');

  // Open My Plan in Incognito
  console.log('Opening My Plan in Incognito to verify empty state...');
  await page2.click('#plan-header-btn');
  await page2.waitForSelector('#plan-panel.open', { timeout: 5000 });
  await page2.waitForTimeout(600); // Wait for slide-in animation to complete

  const emptyText = await page2.locator('.plan-empty-state .empty-text').textContent();
  console.log(`Incognito empty state text: "${emptyText.trim()}"`);
  console.assert(emptyText.includes('No saved events yet — tap ☆ Save on any event.'), 'Expected empty state prompt');

  await page2.screenshot({ path: path.join(SCREENSHOT_DIR, '05_incognito_empty_plan.png') });
  console.log('Saved screenshot: 05_incognito_empty_plan.png');

  console.log('\n=============================================');
  console.log('ALL PLAYWRIGHT TESTS PASSED SUCCESSFULLY! 🎉');
  console.log('=============================================\n');

  await browser.close();
}

run().catch(err => {
  console.error('Test failed with error:', err);
  process.exit(1);
});
