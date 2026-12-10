import { test, expect } from '@playwright/test';

test('user-controlled learning roadmap track selection, configuration, persistence, and track change', async ({ page }) => {
  await page.goto('/roadmap');

  // If a previous roadmap or in-progress workflow is already active in DB, reset to Step 1
  const jobTitleInput = page.getByTestId('roadmap-job-title-input');
  const changeTrackBtn = page.getByTestId('change-track-btn');
  const backToInputBtn = page.getByRole('button', { name: /Back to Input/i });

  await expect(jobTitleInput.or(changeTrackBtn).or(backToInputBtn)).toBeVisible({ timeout: 15_000 });
  if (await changeTrackBtn.isVisible()) {
    await changeTrackBtn.click();
    const modalConfirm = page.getByRole('button', { name: /Continue to Change Track/i });
    if (await modalConfirm.isVisible({ timeout: 2_000 }).catch(() => false)) {
      await modalConfirm.click();
    }
  } else if (await backToInputBtn.isVisible()) {
    await backToInputBtn.click();
  }

  // Step 1: Enter desired job title and request AI track suggestions
  await expect(jobTitleInput).toBeVisible({ timeout: 10_000 });
  await jobTitleInput.fill('Data Engineer');
  await page.getByTestId('analyze-tracks-btn').click();

  // Step 2: Multiple tracks are suggested and NO track is auto-selected
  const grid = page.getByTestId('track-suggestions-grid');
  await expect(grid).toBeVisible({ timeout: 30_000 });

  const trackCards = grid.locator('[data-testid^="track-card-"]');
  await expect(trackCards.nth(1)).toBeVisible();

  const confirmTrackBtn = page.getByTestId('confirm-track-btn');
  await expect(confirmTrackBtn).toBeDisabled();

  // Step 3: Manually select a non-top track (the 2nd suggested track) and confirm
  const secondCard = trackCards.nth(1);
  const selectedTrackName = (await secondCard.locator('h3').innerText()).trim();
  await secondCard.click();

  await expect(confirmTrackBtn).toBeEnabled();
  await confirmTrackBtn.click();

  // Step 4: Configure learning preferences and explicitly generate roadmap
  const generateBtn = page.getByTestId('generate-confirmed-roadmap-btn');
  await expect(generateBtn).toBeVisible({ timeout: 10_000 });
  await generateBtn.click();

  // Step 5: Verify generated roadmap displays the selected track
  await expect(page.getByText(`Track: ${selectedTrackName}`)).toBeVisible({ timeout: 45_000 });

  // Reload page to verify PostgreSQL persistence
  await page.reload();
  await expect(page.getByText(`Track: ${selectedTrackName}`)).toBeVisible({ timeout: 15_000 });

  // Mark the first task as completed and verify Change Track opens the confirmation modal
  const markCompletedBtn = page.getByRole('button', { name: /Mark Completed/i }).first();
  if (await markCompletedBtn.isVisible({ timeout: 3_000 }).catch(() => false)) {
    await markCompletedBtn.click();
    await expect(page.getByRole('button', { name: /Completed \(Undo\)/i }).first()).toBeVisible({ timeout: 10_000 });
  }

  await page.getByTestId('change-track-btn').click();
  await expect(page.getByText(/Change Career Track\?/i)).toBeVisible({ timeout: 5_000 });
});
