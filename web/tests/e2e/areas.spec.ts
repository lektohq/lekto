// Smoke test of every area of the built UI against a real API: each page opens without a console
// error (CSP violations included), and one create-and-remove round trip per kind of dialog.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { expect } from '@playwright/test';
import { expectDeleted, signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-${Date.now()}`;

test('every area opens, and the dialogs create things', async ({ page, admin }) => {
	const problems = watch(page);

	await signIn(page);

	const headings: [string, string][] = [
		['/ui/documents', 'Documents'],
		['/ui/', 'Overview'],
		['/ui/inbox', 'Inbox'],
		['/ui/rules', 'Rules'],
		['/ui/spaces', 'Spaces'],
		['/ui/webhooks', 'Webhooks'],
		['/ui/admin/users', 'Users'],
		['/ui/admin/master-data', 'Master data'],
		['/ui/settings', 'Settings'],
		['/ui/system', 'System']
	];
	for (const [path, heading] of headings) {
		await page.goto(path);
		await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
		// The area loaded: no load problem stands below the heading.
		await page.waitForLoadState('networkidle');
		await expect(page.getByRole('button', { name: 'Try again' }), path).toHaveCount(0);
	}

	// Master data: a contact, deleted from its editor.
	await page.goto('/ui/admin/master-data');
	await page.getByRole('button', { name: 'New contact' }).click();
	await page.getByRole('textbox', { name: 'Name' }).fill(NAME);
	await page.getByRole('button', { name: 'Create' }).click();
	await expect(page.getByText(NAME)).toBeVisible();
	await page.getByRole('button', { name: `Edit ${NAME}` }).click();
	await page.getByRole('button', { name: `Delete “${NAME}”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
	await expectDeleted(page, admin, '/contacts', NAME);

	// Spaces: a space, deleted from its editor.
	await page.goto('/ui/spaces');
	await page.getByRole('button', { name: 'New space' }).click();
	await page.getByRole('textbox', { name: 'Name' }).fill(NAME);
	await page.getByRole('button', { name: 'Create' }).click();
	await expect(page.getByText(NAME).first()).toBeVisible();
	await page.getByRole('button', { name: `Edit ${NAME}` }).click();
	await page.getByRole('button', { name: `Delete “${NAME}”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
	await expectDeleted(page, admin, '/spaces', NAME);

	// Webhooks: create on its page (secret shown once), delete from the list.
	await page.goto('/ui/webhooks/new');
	await page.getByRole('textbox', { name: 'Name' }).fill(NAME);
	await page.getByRole('textbox', { name: 'Target URL' }).fill('http://127.0.0.1:9/hook');
	await page.getByRole('button', { name: 'Create', exact: true }).click();
	await expect(page.getByTestId('secret')).toContainText('whsec_');
	await page.getByRole('button', { name: 'I have stored it' }).click();
	await page.waitForURL(/\/ui\/webhooks\/(?!new$)[^/]+$/);
	// Deleted on its page (web/DESIGN.md: list rows hold no delete).
	await page.getByRole('button', { name: `Delete “${NAME}”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: `Delete` }).click();
	await page.waitForURL('**/ui/webhooks');
	await expectDeleted(page, admin, '/webhooks', NAME);

	// Settings: an API token (shown once), then revoked.
	await page.goto('/ui/settings?tab=tokens');
	await page.getByRole('button', { name: 'New token' }).click();
	await page.getByRole('textbox', { name: 'Name', exact: true }).fill(NAME);
	await page.getByRole('button', { name: 'Create', exact: true }).click();
	await expect(page.getByTestId('secret')).toContainText('lekto_');
	await page.getByRole('button', { name: 'I have stored it' }).click();
	// The token's name opens its dialog, which holds "Revoke".
	await page.getByRole('button', { name: NAME, exact: true }).click();
	await page.getByRole('button', { name: `Revoke “${NAME}”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: 'Revoke' }).click();
	await expectDeleted(page, admin, '/auth/tokens', NAME);

	expect(problems).toEqual([]);
});
