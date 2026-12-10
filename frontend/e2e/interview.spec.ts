import { test, expect } from '@playwright/test';

test('complete interactive interview journey in Chromium', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text());
    }
  });

  // 1. Open Dashboard
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /AI-Powered Mock Interview Platform/i })).toBeVisible();

  // 2. Navigate to Create Interview via UI button
  await page.getByRole('button', { name: /Start New Interview/i }).click();
  await expect(page).toHaveURL(/\/create$/);
  await expect(page.getByPlaceholder('e.g. Jane Doe')).toBeVisible();

  // 3. Fill interview configuration using searchable ERPNext Job Opening selector
  await page.getByPlaceholder('e.g. Jane Doe').fill('Playwright E2E Candidate');
  const searchInput = page.getByTestId('job-opening-search');
  await expect(searchInput).toBeVisible({ timeout: 15_000 });
  await searchInput.fill('Data Engineer');
  const openingSelect = page.getByTestId('job-opening-select');
  await expect(openingSelect).toBeEnabled({ timeout: 15_000 });
  await openingSelect.selectOption({ index: 1 });
  await expect(page.getByTestId('selected-opening-profile')).toBeVisible();
  const qCountInput = page.locator('input[type="number"]').first();
  if (await qCountInput.isVisible()) {
    await qCountInput.fill('2');
  }

  // Submit plan generation (calls live backend + Gemini)
  await page.getByRole('button', { name: /Generate.*Plan|Create Interview/i }).click();

  // 4. Enter Interview Lobby and start interview
  await expect(page.getByRole('button', { name: /Enter Interview Lobby/i })).toBeVisible({ timeout: 45_000 });
  await page.getByRole('button', { name: /Enter Interview Lobby/i }).click();
  await expect(page.getByRole('heading', { name: /Interview Lobby/i })).toBeVisible();

  await page.getByRole('button', { name: /Start Interview Now/i }).click();

  // 5. Verify workspace and first question appear
  await expect(page).toHaveURL(/\/interviews\/[^/]+\/workspace$/);
  const textarea = page.getByPlaceholder(/Type your answer here/i);
  await expect(textarea).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Live Dialogue & Evaluation Timeline/i)).toBeVisible();

  // 6. Enter and submit a brief answer to trigger evaluation & follow-up/progression
  await textarea.fill('Lists are mutable in Python while tuples are immutable.');
  await textarea.press('Enter');

  // 7-8. Wait for AI evaluation response in timeline (exchanges >= 3: opening + answer + response)
  await expect(page.getByText(/3 exchanges|4 exchanges/i)).toBeVisible({ timeout: 45_000 });

  // 9. Submit a follow-up/continuation answer
  await textarea.fill('Tuples can also be used as dictionary keys because they are hashable when containing immutable elements.');
  await textarea.press('Enter');
  await expect(page.getByText(/5 exchanges|6 exchanges/i)).toBeVisible({ timeout: 45_000 });

  // 10. End the interview via UI modal (if not already completed)
  const viewReportLink = page.getByRole('button', { name: /View Comprehensive Report/i });
  if (!(await viewReportLink.isVisible().catch(() => false))) {
    await page.getByRole('button', { name: /End Interview/i }).click();
    const confirmEndBtn = page.getByRole('button', { name: /Confirm|End & Generate|Yes, End/i });
    await expect(confirmEndBtn).toBeVisible();
    await confirmEndBtn.click();
  } else {
    await viewReportLink.click();
  }

  // 11. Open and verify final report
  await expect(page).toHaveURL(/\/interviews\/[^/]+\/report/, { timeout: 45_000 });
  await expect(page.getByText(/Overall Score|Evaluation Report/i).first()).toBeVisible({ timeout: 30_000 });

  const reportUrl = page.url();
  const sessionMatch = reportUrl.match(/\/interviews\/([^/]+)\/report/);
  expect(sessionMatch).not.toBeNull();
  const sessionId = sessionMatch![1];

  // 12. Reload report page and verify persistence
  await page.reload();
  await expect(page.getByText(/Overall Score|Evaluation Report/i).first()).toBeVisible({ timeout: 20_000 });

  // 13. Navigate back to workspace & reload to verify persisted history
  await page.goto(`/interviews/${sessionId}/workspace`);
  await expect(page.getByText(/Interview Session Concluded!/i)).toBeVisible({ timeout: 20_000 });
  await page.reload();
  await expect(page.getByText(/Tuples can also be used as dictionary keys/i)).toBeVisible({ timeout: 20_000 });

  // Verify no fatal console errors
  expect(consoleErrors.filter((e) => !e.includes('403'))).toEqual([]);
});
