// The webhook pages against a real API: a webhook is created on its own page (the secret shown
// once), opened, tested from its page, changed on its edit page and deleted from the list.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { watch } from './watch.ts';
import { expect, test, type Page } from '@playwright/test';

const ADMIN = process.env.LEKTO_ADMIN_USERNAME ?? 'admin';
const ADMIN_PASSWORD = process.env.LEKTO_ADMIN_PASSWORD ?? '';
const NAME = `e2e-webhook-${Date.now()}`;

test.beforeAll(() => {});

/** The webhook the test made, once it has one: deleted afterwards if the test did not. */
let made = '';

test.afterAll(async ({ playwright, baseURL }) => {
	if (!made) return;
	const api = await playwright.request.newContext({ baseURL });
	const login = await api.post('/api/v1/auth/login', {
		data: { username: ADMIN, password: ADMIN_PASSWORD }
	});
	const { csrf_token } = (await login.json()) as { csrf_token: string };
	const gone = await api.delete(`/api/v1/webhooks/${made}`, {
		headers: { 'X-CSRF-Token': csrf_token }
	});
	// Deleted by the test already, or now.
	expect([204, 404]).toContain(gone.status());
	await api.dispose();
});

async function signIn(page: Page) {
	await page.goto('/ui/login');
	await page.getByLabel('Username').fill(ADMIN);
	await page.getByLabel('Password').fill(ADMIN_PASSWORD);
	await page.getByRole('button', { name: 'Sign in' }).click();
	await page.waitForURL('**/ui/');
}

test('a webhook is created, tested, changed and deleted', async ({ page }) => {
	const problems = watch(page);
	await signIn(page);

	// Created on its own page, with a header of its own; the secret is shown once.
	await page.goto('/ui/webhooks');
	// The header's link; an empty list leads to the new one too.
	await page.getByRole('link', { name: 'New webhook' }).first().click();
	await page.waitForURL('**/ui/webhooks/new');
	await expect(page.getByRole('heading', { name: 'New webhook', level: 1 })).toBeVisible();
	// "Create" stays enabled: sent incomplete, it creates nothing and marks what is missing
	// (web/DESIGN.md, "Saving and leaving").
	const create = page.getByRole('button', { name: 'Create', exact: true });
	const name = page.getByRole('textbox', { name: 'Name', exact: true });
	const target = page.getByRole('textbox', { name: 'Target URL' });
	await create.click();
	await expect(page.getByText('Please check the marked fields.')).toBeVisible();
	await expect(name).toHaveAttribute('aria-invalid', 'true');
	await expect(target).toHaveAttribute('aria-invalid', 'true');
	await expect(page).toHaveURL(/\/ui\/webhooks\/new$/);
	await name.fill(NAME);
	await target.fill('http://127.0.0.1:9/hook');
	await expect(name).not.toHaveAttribute('aria-invalid');
	// A new header needs a value.
	await page.getByRole('button', { name: 'Add header' }).click();
	await page.getByLabel('Header name').fill('Authorization');
	const value = page.getByLabel('Header value');
	await expect(value).toHaveAttribute('aria-invalid', 'true');
	await create.click();
	// Only this click moves the focus from the header's name to the value it misses (the first
	// marked field); the message and the address below were so before it already.
	await expect(value).toBeFocused();
	await expect(page.getByText('Please check the marked fields.')).toBeVisible();
	await expect(page).toHaveURL(/\/ui\/webhooks\/new$/);
	await value.fill('Bearer t0ken');
	await expect(value).not.toHaveAttribute('aria-invalid');
	await create.click();
	await expect(page.getByTestId('secret')).toContainText('whsec_');
	await page.getByRole('button', { name: 'I have stored it' }).click();

	// The webhook's page: name, URL, deliveries. A test goes nowhere (port 9), its delivery shows.
	await page.waitForURL(/\/ui\/webhooks\/(?!new$)[^/]+$/);
	const url = page.url();
	made = url.split('/').pop()!;
	await expect(page.getByRole('heading', { name: NAME, level: 1 })).toBeVisible();
	await expect(page.getByText('http://127.0.0.1:9/hook')).toBeVisible();
	await expect(page.getByText('No deliveries yet.')).toBeVisible();
	await page.getByRole('button', { name: 'Send test' }).click();
	await expect(page.getByText(/^Test failed/)).toBeVisible();
	// A test is sent once: its row says what came of it, the next row why. The rows of other events
	// are not counted.
	const sent = page
		.getByRole('row')
		.filter({ has: page.getByRole('cell', { name: 'Test', exact: true }) });
	await expect(sent).toHaveCount(1);
	await expect(sent.getByRole('cell', { name: 'Gave up' })).toBeVisible();
	await expect(sent.locator('xpath=following-sibling::tr[1]')).toHaveText(/cannot connect/);

	// Changed on the edit page: the stored header keeps its value, signing stops, a new name.
	await page.getByRole('link', { name: 'Edit' }).click();
	await page.waitForURL(`${url}/edit`);
	await expect(page.getByRole('heading', { name: `Edit ${NAME}`, level: 1 })).toBeVisible();
	await expect(page.getByLabel('Header value')).toHaveAttribute('placeholder', 'unchanged');
	await page.getByRole('textbox', { name: 'Name', exact: true }).fill(`${NAME} v2`);
	await page.getByRole('switch', { name: 'Sign requests' }).uncheck();
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await page.waitForURL(url);
	await expect(page.getByRole('heading', { name: `${NAME} v2`, level: 1 })).toBeVisible();
	await expect(page.getByText('Unsigned')).toBeVisible();

	// Cancelling the editor changes nothing.
	await page.getByRole('link', { name: 'Edit' }).click();
	await page.waitForURL(`${url}/edit`);
	await page.getByRole('textbox', { name: 'Name', exact: true }).fill('dropped');
	await page.getByRole('link', { name: 'Cancel' }).click();
	await page.waitForURL(url);
	await expect(page.getByRole('heading', { name: `${NAME} v2`, level: 1 })).toBeVisible();

	// Deleted on its page, then gone from the list.
	await page.getByRole('button', { name: `Delete “${NAME} v2”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
	await page.waitForURL('**/ui/webhooks');
	await expect(page.getByText(`${NAME} v2`)).toHaveCount(0);

	expect(problems).toEqual([]);
});
