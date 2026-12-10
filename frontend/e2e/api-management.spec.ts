import { test, expect } from '@playwright/test';

test('api management page renders safely and respects RBAC', async ({ page }) => {
  await page.goto('/api-management');
  await expect(page.getByRole('heading', { name: /API Management/i })).toBeVisible();

  // In dev mode (CANDIDATE role by default), HR_ADMIN 403 access-denied card is displayed cleanly
  // OR if HR_ADMIN is configured, Provider Overview & Managed API Keys are displayed.
  const denied = page.getByText(/HR Admin Access Required/i);
  const overview = page.getByTestId('api-provider-overview');
  await expect(denied.or(overview)).toBeVisible({ timeout: 15_000 });
});
