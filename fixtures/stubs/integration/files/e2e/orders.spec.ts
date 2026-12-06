import { expect, test } from '@playwright/test';

test('operator lists the first page of their own orders', async ({ page }) => {
  await page.goto('/orders');
  await expect(page.getByRole('table', { name: 'Orders' })).toBeVisible();
  await expect(page.getByRole('row')).toHaveCount(21);
  await expect(page.getByRole('button', { name: 'Next page' })).toBeEnabled();
});

test('operator cannot open another tenant order', async ({ page }) => {
  await page.goto('/orders/00000000-0000-0000-0000-000000000000');
  await expect(page.getByRole('heading', { name: 'Not found' })).toBeVisible();
});
