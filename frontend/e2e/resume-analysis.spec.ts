import { test, expect } from '@playwright/test';

test('resume analysis: upload, refresh persistence, manual JD and ERPNext Job Opening', async ({ page }) => {
  await page.goto('/resume-analysis');
  await expect(page.getByRole('heading', { name: /Resume vs Job Description Analysis/i })).toBeVisible();

  // Scenario A: Upload a resume
  const fileInput = page.locator('input[type="file"]');
  await fileInput.setInputFiles({
    name: 'playwright_de_cv.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from(
      'Ahmed Sayed\nSenior Data Engineer with 5 years experience in Python, SQL, Apache Airflow, Apache Spark, Kafka, dbt, PostgreSQL, and Docker.'
    ),
  });

  await expect(page.getByTestId('resume-upload-success')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText('playwright_de_cv.txt').first()).toBeVisible();

  // Analyze button should be disabled until JD is entered
  const analyzeBtn = page.getByTestId('analyze-resume-btn');
  await expect(analyzeBtn).toBeDisabled();

  await page.getByPlaceholder(/Job Title/i).fill('Data Engineer');
  await page.getByPlaceholder(/Paste the full job description/i).fill(
    'We need a Data Engineer experienced in Python, SQL, Apache Airflow, Spark, and PostgreSQL.'
  );
  await expect(analyzeBtn).toBeEnabled();
  await analyzeBtn.click();

  await expect(page.getByText(/Advisory Match Report/i)).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText(/Overall Match/i)).toBeVisible();

  // Refresh page and verify uploaded resume persists and remains selectable
  await page.reload();
  await expect(page.getByText('playwright_de_cv.txt').first()).toBeVisible({ timeout: 15_000 });

  // Scenario B: ERPNext Job Opening mode (no 403, loads catalog, shows profile, runs analysis)
  await page.getByRole('button', { name: /ERPNext Job Opening/i }).click();
  const searchInput = page.getByTestId('resume-job-opening-search');
  await expect(searchInput).toBeVisible({ timeout: 15_000 });
  await searchInput.fill('Data Engineer');

  const openingSelect = page.getByTestId('resume-job-opening-select');
  await openingSelect.selectOption('HR-OPN-2026-0033');
  await expect(page.getByTestId('resume-opening-profile')).toBeVisible();
  await expect(page.getByTestId('resume-opening-profile')).toContainText('HR-OPN-2026-0033');

  await analyzeBtn.click();
  await expect(page.getByText(/Advisory Match Report/i)).toBeVisible({ timeout: 45_000 });

  // Clean up test resume via Delete button
  const deleteBtn = page.getByRole('button', { name: /Delete resume/i }).first();
  if (await deleteBtn.isVisible()) {
    await deleteBtn.click();
  }
});
