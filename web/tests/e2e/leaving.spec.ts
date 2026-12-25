// What a dialog holds as the person leaves the page, in the browser's own history: typed text is
// asked about before the back button or a reload drops it, and the dialog closes with the page.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
import { expect } from '@playwright/test';
import { expectDeleted, signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-leaving-${Date.now()}`;

test('a dialog with typed text asks before the page is left', async ({ page, admin }) => {
	const problems = watch(page);
	await signIn(page);

	const name = page.getByRole('dialog').getByRole('textbox', { name: 'Name', exact: true });
	const question = page.getByRole('alertdialog', { name: 'Discard your changes?' });
	const areas = page.getByRole('navigation').first();
	// A dialog of its page, and one the app's frame holds over every page.
	const dialogs: [string, string][] = [
		['Spaces', 'New space'],
		['Master data', 'New contact']
	];
	for (const [area, create] of dialogs) {
		await areas.getByRole('link', { name: 'Documents' }).click();
		await expect(page.getByRole('heading', { name: 'Documents', level: 1 })).toBeVisible();
		await areas.getByRole('link', { name: area }).click();
		await page.getByRole('button', { name: create }).click();
		await name.fill('Typed');
		const place = page.url();

		// Kept: the dialog stands with its text, the page as it was.
		await page.evaluate(() => history.back());
		await question.getByRole('button', { name: 'Cancel' }).click();
		await expect(question).toHaveCount(0);
		await expect(name).toHaveValue('Typed');
		expect(page.url()).toBe(place);

		// Discarded: back to the page before, without the dialog.
		await page.evaluate(() => history.back());
		await question.getByRole('button', { name: 'Discard' }).click();
		await expect(page.getByRole('heading', { name: 'Documents', level: 1 })).toBeVisible();
		await expect(page.getByRole('dialog')).toHaveCount(0);

		// With nothing typed it goes back unasked, and the dialog with it.
		await page.evaluate(() => history.forward());
		await page.getByRole('button', { name: create }).click();
		await expect(name).toBeVisible();
		await page.evaluate(() => history.back());
		await expect(page.getByRole('heading', { name: 'Documents', level: 1 })).toBeVisible();
		await expect(page.getByRole('dialog')).toHaveCount(0);
	}

	// A secret shown once: the back button asks whether it is stored.
	await page.goto('/ui/settings');
	await page
		.getByRole('navigation', { name: 'Parts of the settings' })
		.getByRole('link', { name: 'API tokens' })
		.click();
	await page.getByRole('button', { name: 'New token' }).click();
	await name.fill(NAME);
	await page.getByRole('button', { name: 'Create', exact: true }).click();
	const secret = page.getByTestId('secret');
	await expect(secret).toContainText('lekto_');
	await page.evaluate(() => history.back());
	const stored = page.getByRole('alertdialog', { name: 'Have you stored it?' });
	await stored.getByRole('button', { name: 'Cancel' }).click();
	await expect(stored).toHaveCount(0);
	await expect(secret).toContainText('lekto_');
	await page.getByRole('button', { name: 'I have stored it' }).click();
	await expect(secret).toHaveCount(0);
	await page.getByRole('button', { name: NAME, exact: true }).click();
	await page.getByRole('button', { name: `Revoke “${NAME}”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: 'Revoke' }).click();
	await expectDeleted(page, admin, '/auth/tokens', NAME);

	// A reload: the browser's own question.
	await page.goto('/ui/spaces');
	await page.getByRole('button', { name: 'New space' }).click();
	await name.pressSequentially('Typed');
	const asked = page.waitForEvent('dialog');
	void page.evaluate(() => location.reload()).catch(() => {});
	const own = await asked;
	expect(own.type()).toBe('beforeunload');
	await own.dismiss();
	await expect(name).toHaveValue('Typed');
	await page.getByRole('button', { name: 'Cancel' }).click();

	expect(problems).toEqual([]);
});
