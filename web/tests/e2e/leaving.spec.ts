// Leaving a page and coming back, in the browser's own history: the back button closes what is open
// over the page before it leaves it; what a dialog holds is asked about before the back button, the
// forward button or a reload drops it; a document the Beam opened leads back to the place.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
import { expect, type Locator, type Page } from '@playwright/test';
import { expectDeleted, signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-leaving-${Date.now()}`;

let documents: string[] = [];

test.beforeAll(async ({ admin }) => {
	documents = await admin.uploadProcessed(NAME);
});

test.afterAll(async ({ admin }) => admin.discardDocuments(...documents));

const back = (page: Page) => page.evaluate(() => history.back());
const area = (page: Page, name: string) => page.getByRole('heading', { name, level: 1 });

/** From the settings on to their API tokens. */
async function openTokens(page: Page) {
	const parts = page.getByRole('navigation', { name: 'Parts of the settings' });
	const tab = parts.getByRole('link', { name: 'API tokens' });
	await tab.click();
	await expect(tab).toHaveAttribute('aria-current', 'page');
	await expect(tab).toBeFocused();
}

test('a document the Beam opened leads back to the place, without the Beam', async ({ page }) => {
	const problems = watch(page);
	await signIn(page);

	const list = area(page, 'Documents');
	const title = page.locator('#doc-title');
	const ways: [string, () => Promise<unknown>][] = [
		['its link', () => page.getByRole('link', { name: 'Back to Documents' }).click()],
		['Escape', () => page.keyboard.press('Escape')],
		['the back button', () => back(page)]
	];
	for (const [way, leave] of ways) {
		await page.getByRole('navigation').first().getByRole('link', { name: 'Documents' }).click();
		await page.locator(`[data-list-item="${documents[0]}"] a`).first().click();
		await page.getByRole('dialog').getByRole('button', { name: 'Open document' }).click();
		await expect(title).toBeVisible();
		await expect(page.getByRole('dialog')).toHaveCount(0);

		await leave();
		await expect(title, way).toHaveCount(0);
		await expect(list, way).toBeVisible();
		await expect(page.getByRole('dialog'), way).toHaveCount(0);

		// Nothing of the Beam stands between: one more step leads to the page before.
		await back(page);
		await expect(page).toHaveURL(/\/ui\/$/);
		await expect(list).toHaveCount(0);
	}

	expect(problems).toEqual([]);
});

test('the back button closes what is open over a page, the topmost first, before it leaves it', async ({
	page
}) => {
	const problems = watch(page);
	await signIn(page);
	/** What `button` opens closes with the back button, it alone: the page and the focus stay. */
	const closes = async (button: Locator, opened: Locator) => {
		const place = page.url();
		await button.click();
		await expect(opened).toBeVisible();
		await back(page);
		await expect(opened).toHaveCount(0);
		await expect(button).toBeFocused();
		expect(page.url()).toBe(place);
	};
	const button = (name: string | RegExp) => page.getByRole('button', { name });
	const areas = page.getByRole('navigation', { name: 'Main navigation' });

	await areas.getByRole('link', { name: 'Inbox' }).click();
	await expect(area(page, 'Inbox')).toBeVisible();
	await closes(button('Upload').first(), page.getByRole('dialog', { name: 'Upload' }));
	await closes(button(/^Account /), page.getByRole('menu'));

	await button(/^Account /).click();
	await page.getByRole('menuitem', { name: 'Settings' }).click();
	await openTokens(page);
	await closes(button('About API tokens'), page.getByRole('dialog', { name: 'About API tokens' }));
	const token = page.getByRole('dialog', { name: 'New token' });
	await button('New token').click();
	await closes(token.getByLabel('Access'), page.getByRole('listbox'));
	await closes(
		token.getByRole('button', { name: 'Choose in the calendar' }),
		page.getByRole('dialog', { name: 'Choose in the calendar' })
	);
	await back(page);
	await expect(token).toHaveCount(0);
	// Nothing is open any more: the tab before, then the page before, which the menu led from.
	await back(page);
	await expect(page).toHaveURL(/\/ui\/settings$/);
	await back(page);
	await expect(area(page, 'Inbox')).toBeVisible();

	await page.setViewportSize({ width: 390, height: 844 });
	const menu = page.getByRole('dialog', { name: 'Main navigation' });
	await closes(button('Open navigation'), menu);
	await button('Open navigation').click();
	await menu.getByRole('link', { name: 'Documents' }).click();
	await expect(area(page, 'Documents')).toBeVisible();
	await expect(menu).toHaveCount(0);
	await closes(button('Filters'), page.getByRole('dialog', { name: 'Filters' }));
	await closes(button(/^Sort: /), page.getByRole('menu'));
	await back(page);
	await expect(area(page, 'Inbox')).toBeVisible();

	expect(problems).toEqual([]);
});

test('a dialog with typed text asks before it closes or the page is left', async ({
	page,
	admin
}) => {
	const problems = watch(page);
	await signIn(page);

	const dialog = page.getByRole('dialog');
	const name = dialog.getByRole('textbox', { name: 'Name', exact: true });
	const question = page.getByRole('alertdialog', { name: 'Discard your changes?' });
	const areas = page.getByRole('navigation').first();
	// A dialog of its page, and one the app's frame holds over every page.
	const dialogs: [string, string][] = [
		['Spaces', 'New space'],
		['Master data', 'New contact']
	];
	for (const [there, create] of dialogs) {
		await areas.getByRole('link', { name: 'Documents' }).click();
		await expect(area(page, 'Documents')).toBeVisible();
		await areas.getByRole('link', { name: there }).click();
		await page.getByRole('button', { name: create }).click();
		await name.fill('Typed');
		const place = page.url();

		// Kept, by the button or with the back button once more: the dialog stands with its text.
		for (const keep of [
			() => question.getByRole('button', { name: 'Cancel' }).click(),
			() => back(page)
		]) {
			await back(page);
			await expect(question).toBeVisible();
			await keep();
			await expect(question).toHaveCount(0);
			await expect(name).toHaveValue('Typed');
			expect(page.url()).toBe(place);
		}

		// Discarded: the dialog closes, the page stays.
		await back(page);
		await question.getByRole('button', { name: 'Discard' }).click();
		await expect(dialog).toHaveCount(0);
		await expect(area(page, there)).toBeVisible();
		expect(page.url()).toBe(place);

		// With nothing typed it closes unasked, and the next press leaves the page.
		await page.getByRole('button', { name: create }).click();
		await expect(name).toBeVisible();
		await back(page);
		await expect(dialog).toHaveCount(0);
		expect(page.url()).toBe(place);
		await back(page);
		await expect(area(page, 'Documents')).toBeVisible();

		// Forward leaves the page as a link does: asked first, and the dialog goes with it.
		await areas.getByRole('link', { name: there }).click();
		await areas.getByRole('link', { name: 'Documents' }).click();
		await expect(area(page, 'Documents')).toBeVisible();
		await back(page);
		await page.getByRole('button', { name: create }).click();
		await name.fill('Typed');
		await page.evaluate(() => history.forward());
		await question.getByRole('button', { name: 'Discard' }).click();
		await expect(area(page, 'Documents')).toBeVisible();
		await expect(dialog).toHaveCount(0);
	}

	// A secret shown once: the back button asks whether it is stored.
	await page.goto('/ui/settings');
	await openTokens(page);
	await page.getByRole('button', { name: 'New token' }).click();
	await name.fill(NAME);
	await page.getByRole('button', { name: 'Create', exact: true }).click();
	const secret = page.getByTestId('secret');
	await expect(secret).toContainText('lekto_');
	await back(page);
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
