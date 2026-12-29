import { expect, test } from '@playwright/test';

// Every test reserves for an event of its own, so no test sees another's seats.
const open = async (page, event) => {
  const response = await page.goto(`/?event=${event}`);
  expect(response.status()).toBe(200);
};
const reserve = async (page, seats) => {
  await page.getByLabel('Seats', { exact: true }).fill(String(seats));
  await page.getByRole('button', { name: 'Reserve' }).click();
};
const left = (page) => page.getByRole('status', { name: 'Seats left' });

test('SEATS-1 the page shows how many seats are left', async ({ page }) => {
  await open(page, 'shows');
  await expect(page).toHaveTitle('Seat reservation');
  await expect(page.getByRole('heading', { name: 'Seat reservation' })).toBeVisible();
  await expect(left(page)).toHaveText('6 seats left');
});

test('SEATS-1 a reservation is confirmed and lowers the number shown', async ({ page }) => {
  await open(page, 'confirms');
  await reserve(page, 2);
  await expect(page.getByRole('alert')).toHaveText('Reserved 2.');
  await expect(left(page)).toHaveText('4 seats left');
  await page.reload();
  await expect(left(page)).toHaveText('4 seats left');
});

test('SEATS-1 the form sends the seats and the server answers with what is left', async ({ page }) => {
  await open(page, 'sends');
  const answered = page.waitForResponse((r) => r.url().endsWith('/events/sends') && r.request().method() === 'POST');
  await reserve(page, 3);
  const response = await answered;
  expect(response.request().postDataJSON()).toEqual({ seats: 3 });
  expect(response.status()).toBe(201);
  expect(await response.json()).toEqual({ reserved: 3, left: 3 });
});

test('SEATS-1 more seats than are left are refused', async ({ page }) => {
  await open(page, 'refuses');
  await reserve(page, 4);
  await expect(left(page)).toHaveText('2 seats left');
  await reserve(page, 3);
  await expect(page.getByRole('alert')).toHaveText('Only 2 left.');
  await expect(left(page)).toHaveText('2 seats left');
});

test('SEATS-1 the form closes when the last seat is taken', async ({ page }) => {
  await open(page, 'closes');
  await reserve(page, 4);
  await expect(left(page)).toHaveText('2 seats left');
  await reserve(page, 2);
  await expect(left(page)).toHaveText('Sold out');
  await expect(page.getByRole('button', { name: 'Reserve' })).toBeDisabled();
});
