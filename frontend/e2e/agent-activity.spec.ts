import { test, expect } from '@playwright/test';

test('agent activity center: live execution trace, workspace panel, filtering, and history', async ({ page }) => {
  // 1. Create a Data Engineer interview
  await page.goto('/create');
  await page.getByPlaceholder('e.g. Jane Doe').fill('Agent Activity E2E');
  const searchInput = page.getByTestId('job-opening-search');
  await expect(searchInput).toBeVisible({ timeout: 15_000 });
  await searchInput.fill('Data Engineer');
  const openingSelect = page.getByTestId('job-opening-select');
  await expect(openingSelect).toBeEnabled({ timeout: 15_000 });
  await openingSelect.selectOption('HR-OPN-2026-0033');

  await page.getByRole('button', { name: /Generate.*Plan|Create Interview/i }).click();
  await expect(page.getByRole('button', { name: /Enter Interview Lobby/i })).toBeVisible({ timeout: 45_000 });
  await page.getByRole('button', { name: /Enter Interview Lobby/i }).click();

  // 2. Start interview
  await page.getByRole('button', { name: /Start Interview Now/i }).click();
  await expect(page).toHaveURL(/\/interviews\/[^/]+\/workspace$/);
  const urlMatch = page.url().match(/\/interviews\/([^/]+)\/workspace/);
  expect(urlMatch).not.toBeNull();
  const sessionId = urlMatch![1];

  // 3. Verify unobtrusive Agent Activity panel in workspace
  const wsPanel = page.getByTestId('workspace-agent-activity-panel');
  await expect(wsPanel).toBeVisible({ timeout: 15_000 });
  await wsPanel.locator('button').first().click();
  await expect(wsPanel).toContainText(/Open Full Agent Activity Center/i);

  // 4. Answer a question briefly to trigger evaluation + follow-up/progression
  const textarea = page.getByPlaceholder(/Type your answer here/i);
  await expect(textarea).toBeVisible({ timeout: 30_000 });
  await textarea.fill('I use indexes.');
  await textarea.press('Enter');
  await expect(page.getByText(/3 exchanges|4 exchanges/i)).toBeVisible({ timeout: 45_000 });

  // 5. End interview
  const viewReportBtn = page.getByRole('button', { name: /View Comprehensive Report/i });
  if (!(await viewReportBtn.isVisible().catch(() => false))) {
    await page.getByRole('button', { name: /End Interview/i }).click();
    const confirmEndBtn = page.getByRole('button', { name: /Confirm|End & Generate|Yes, End/i });
    await expect(confirmEndBtn).toBeVisible();
    await confirmEndBtn.click();
  }
  await expect(page).toHaveURL(/\/interviews\/[^/]+\/report/, { timeout: 45_000 });

  // 6. Open Agent Activity Center for this session & verify real events
  await page.goto(`/agent-activity/${sessionId}`);
  await expect(page.getByTestId('activity-overview')).toBeVisible({ timeout: 15_000 });
  const timeline = page.getByTestId('activity-timeline');
  await expect(timeline).toBeVisible({ timeout: 15_000 });
  await expect(timeline).toContainText(/InterviewPlanner|IntentClassifier|TechnicalEvaluator|ScoreOptimizer/);

  // 7. Click first timeline event and verify Event Details drawer
  await timeline.locator('button').first().click();
  const detail = page.getByTestId('activity-event-detail');
  await expect(detail).toContainText(/Agent:|Node:/);

  // 8. Test search filter
  const activitySearch = page.getByTestId('activity-search-input');
  await activitySearch.fill('ERPNext');
  await expect(timeline).toContainText(/erpnext_job_opening_lookup|ERPNext/i);
  await activitySearch.fill('');

  // 9. Reload and verify historical trace persists
  await page.reload();
  await expect(page.getByTestId('activity-timeline')).toBeVisible({ timeout: 15_000 });
});
