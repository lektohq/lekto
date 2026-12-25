// The webhook pages against a real API: a webhook is created on its own page (the secret shown
// once), opened, tested from its page, changed on its edit page and deleted from the list.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { expect } from '@playwright/test';
import { expectDeleted, signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-webhook-${Date.now()}`;

/** The webhook the test made, once it has one: deleted afterwards if the test did not get so far. */
let made = '';

test.afterEach(({ admin }, { status }) => admin.discard('/webhooks', made, status === 'passed'));

test('a webhook is created, tested, changed and deleted', async ({ page, admin }) => {
	const problems = watch(page);
	await signIn(page);

	// Created on its own page, with a header of its own; the secret is shown once.
	await page.goto('/ui/webhooks');
	// By the menu in the head, which stands over an empty list and over a full one.
	await page.getByRole('button', { name: 'New webhook', exact: true }).click();
	await page.getByRole('menuitem', { name: 'Create empty' }).click();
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

	// Changed on the edit page: the stored header stays, signing stops, a new name.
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
	expect((await admin.call('get', `/webhooks/${made}`)).headers).toEqual(['Authorization']);

	// Opened from the list, a screen reader hears its name, though that is loaded only then.
	await page.goto('/ui/webhooks');
	await page.getByRole('link', { name: `${NAME} v2`, exact: true }).click();
	await page.waitForURL(url);
	const said = page.locator('[aria-live]').filter({ hasText: `${NAME} v2 · Lekto DMS` });
	await expect(said).not.toHaveCount(0);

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
	await expectDeleted(page, admin, '/webhooks', `${NAME} v2`);

	expect(problems).toEqual([]);
});
