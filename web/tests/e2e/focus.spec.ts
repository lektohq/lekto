// The focus never falls to the page (web/DESIGN.md, "Focus"), where only a browser tells: a control
// that is disabled while it has the focus, a row that goes with it, a layer that closes, and a
// navigation, which scrolls and lets go of the focus. Drives the keyboard alone and saves nothing.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { expect, type Locator, type Page } from '@playwright/test';
import { signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

/** Press a key on the element, as who came there by the keyboard. */
async function press(target: Locator, key = 'Enter') {
	await target.focus();
	await target.page().keyboard.press(key);
}

test('a tab keeps the focus', async ({ page }) => {
	const problems = watch(page);
	await signIn(page);
	const bars: [string, string][] = [
		['/ui/inbox', 'Inbox view'],
		['/ui/system', 'Areas of the system page'],
		['/ui/settings', 'Parts of the settings'],
		['/ui/admin/master-data', 'Master data'],
		['/ui/admin/users', 'Users']
	];
	for (const [path, name] of bars) {
		await page.goto(path);
		const bar = page.getByRole('main').getByRole('navigation', { name, exact: true });
		const tabs = bar.getByRole('link');
		await expect(tabs.nth(1), path).toBeVisible();
		for (let index = (await tabs.count()) - 1; index >= 0; index--) {
			const tab = tabs.nth(index);
			await press(tab);
			await expect(tab, `${path}, tab ${index}`).toHaveAttribute('aria-current', 'page');
			await expect(tab, `${path}, tab ${index}`).toBeFocused();
		}
	}
	expect(problems).toEqual([]);
});

/** 60 contacts: three pages of the list. */
async function manyContacts(page: Page) {
	const contacts = Array.from({ length: 60 }, (_, index) => ({
		id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
		name: `Muster ${index}`,
		created_at: '2026-01-01T00:00:00Z',
		document_count: 0,
		aliases: [],
		identifiers: [],
		group_ids: [],
		topic_ids: []
	}));
	await page.route(/\/api\/v1\/contacts(\?.*)?$/, (route) => route.fulfill({ json: contacts }));
}

test('a page turned leaves the focus on its button', async ({ page }) => {
	const problems = watch(page);
	await signIn(page);
	await manyContacts(page);
	await page.goto('/ui/admin/master-data');
	const pages = page.getByRole('navigation', { name: 'Pages' });
	const button = (name: string) => pages.getByRole('button', { name, exact: true });

	await press(button('Next page'));
	await expect(pages.getByText('26 – 50 of 60')).toBeVisible();
	await expect(button('Next page')).toBeFocused();
	// The list shows from its top.
	expect(await page.evaluate(() => window.scrollY)).toBe(0);
	// The last page: nothing more to turn, the number of the page has it.
	await page.keyboard.press('Enter');
	await expect(pages.getByText('51 – 60 of 60')).toBeVisible();
	await expect(button('Page 3')).toBeFocused();
	expect(problems).toEqual([]);
});

test('what is disabled, goes or closes hands the focus on', async ({ page }) => {
	const problems = watch(page);
	await signIn(page);

	// Disabled by its own action: it keeps the focus, and is off once the focus leaves it.
	await page.goto('/ui/documents?date_from=2026-01-01');
	const reset = page.getByRole('complementary').getByRole('button', { name: 'Reset', exact: true });
	await press(reset);
	await expect(page).not.toHaveURL(/date_from/);
	await expect(reset).toHaveAttribute('aria-disabled', 'true');
	await expect(reset).toBeFocused();
	await page.keyboard.press('Tab');
	await expect(reset).toHaveJSProperty('disabled', true);

	// Gone with its row: the row before, then the button that adds one.
	await page.goto('/ui/webhooks/new');
	const headers = page.getByRole('group', { name: 'Headers' });
	const add = headers.getByRole('button', { name: 'Add header' });
	for (const name of ['X-One', 'X-Two']) {
		await add.click();
		await headers.getByRole('textbox', { name: 'Header name' }).last().fill(name);
	}
	await press(headers.getByRole('button', { name: 'Remove header X-Two' }));
	await expect(headers.getByRole('button', { name: 'Remove header X-One' })).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(add).toBeFocused();

	// The box of an info button: the focus goes in and comes back.
	const about = page.getByRole('button', { name: 'About Headers' });
	await press(about);
	const box = page.getByRole('dialog', { name: 'About Headers' });
	await expect(box).toBeFocused();
	await page.keyboard.press('Escape');
	await expect(box).toHaveCount(0);
	await expect(about).toBeFocused();
	expect(problems).toEqual([]);
});
