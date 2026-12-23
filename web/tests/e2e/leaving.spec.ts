// What a dialog holds as the person leaves the page, in the browser's own history: typed text is
// asked about before the back button or a reload drops it, and the dialog closes with the page.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
import { watch } from './watch.ts';
import { expect, test } from '@playwright/test';

const ADMIN = process.env.LEKTO_ADMIN_USERNAME ?? 'admin';
const ADMIN_PASSWORD = process.env.LEKTO_ADMIN_PASSWORD ?? '';

test('a dialog with typed text asks before the page is left', async ({ page }) => {
	const problems = watch(page);
	await page.goto('/ui/login');
	await page.getByLabel('Username').fill(ADMIN);
	await page.getByLabel('Password').fill(ADMIN_PASSWORD);
	await page.getByRole('button', { name: 'Sign in' }).click();
	await page.waitForURL('**/ui/');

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
