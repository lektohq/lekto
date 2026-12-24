// The keyboard shortcuts of the built UI against a real API: the dialog by `?`, the areas by G
// and a letter, J, K, Shift+Enter and Esc through the documents, Ctrl+Enter in a dialog, and the
// switch that turns the shortcuts of a single key off (web/DESIGN.md, "Keyboard shortcuts").
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { expect, type Page } from '@playwright/test';
import { signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-keys-${Date.now()}`;

let documents: string[] = [];

test.beforeAll(async ({ admin }) => {
	await admin.call('put', '/auth/me/preferences', { character_keys: true });
	// Two documents to step through.
	documents = await admin.uploadProcessed(`${NAME}-one`, `${NAME}-two`);
});

/** The documents `shown` as the browser sees them once they have an archive: the OCR node done,
 * the original served as the archive. */
async function seenArchived(page: Page, shown: (string | null)[]) {
	const ids = shown.join('|');
	await page.route(new RegExp(`/api/v1/documents/(${ids})$`), async (route) => {
		if (route.request().method() !== 'GET') return route.fallback();
		const response = await route.fetch();
		const found = (await response.json()) as {
			processing: { nodes: { node: string; status: string; outcome: string | null }[] };
		};
		found.processing.nodes = found.processing.nodes.map((state) =>
			state.node === 'ocr' ? { ...state, status: 'done', outcome: 'ok' } : state
		);
		await route.fulfill({ response, json: found });
	});
	await page.route(new RegExp(`/api/v1/documents/(${ids})/archive$`), async (route) =>
		route.fulfill({
			response: await route.fetch({
				url: route
					.request()
					.url()
					.replace(/archive$/, 'original')
			})
		})
	);
}

test.afterAll(async ({ admin }) => {
	// The admin keeps the shortcuts on, whatever the spec left.
	await admin.call('put', '/auth/me/preferences', { character_keys: true });
	await admin.discardDocuments(...documents);
});

test('the shortcuts lead through the areas, the documents and the dialogs', async ({ page }) => {
	const problems = watch(page);
	await signIn(page);

	// `?` shows them all; Esc closes the dialog.
	await page.keyboard.press('?');
	const dialog = page.getByRole('dialog', { name: 'Keyboard shortcuts' });
	await expect(dialog).toBeVisible();
	await expect(dialog.getByText('Users')).toBeVisible();
	// Its list has the focus as it opens, longer than it shows: Page Down scrolls it at once.
	const list = dialog.getByRole('region', { name: 'Keyboard shortcuts' });
	await expect(list).toBeFocused();
	expect(await list.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(true);
	await page.keyboard.press('PageDown');
	await expect.poll(() => list.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();

	// G and a letter go to an area; the admins' too.
	for (const [key, path] of [
		['i', '/ui/inbox'],
		['d', '/ui/documents'],
		['u', '/ui/admin/users'],
		['h', '/ui/']
	]) {
		await page.keyboard.press('g');
		await page.keyboard.press(key);
		await expect(page).toHaveURL(new RegExp(`${path}$`));
	}

	// J, K and Shift+Enter through the list, J to the next document, Esc back.
	await page.goto('/ui/documents');
	const items = page.locator('[data-list-item]');
	await expect(items.nth(1)).toBeVisible();
	const first = await items.nth(0).getAttribute('data-list-item');
	const second = await items.nth(1).getAttribute('data-list-item');
	// The item with the focus (on its link; an item may hold more than one).
	const focused = () =>
		page.evaluate(
			() => document.activeElement?.closest<HTMLElement>('[data-list-item]')?.dataset.listItem
		);
	// J to the first item, J to the second, K back to the first.
	for (const [key, item] of [
		['j', first],
		['j', second],
		['k', first]
	] as const) {
		await page.keyboard.press(key);
		await expect.poll(focused).toBe(item);
	}
	// The first two documents of the list, as the browser sees them with an archive.
	await seenArchived(page, [first, second]);
	await page.keyboard.press('Shift+Enter');
	await expect(page).toHaveURL(new RegExp(`/ui/documents/${first}`));
	const firstPage = page.getByRole('document').getByRole('img', { name: /^Page 1 of \d+$/ });
	await expect(firstPage).toBeVisible();
	// J once the document knows its neighbours: its arrows stand.
	await expect(page.getByRole('link', { name: 'Next document' })).toBeVisible();
	await page.keyboard.press('j');
	await expect(page).toHaveURL(new RegExp(`/ui/documents/${second}`));
	await expect(page.getByRole('link', { name: 'Previous document' })).toBeVisible();
	await expect(firstPage).toBeVisible();
	await page.unrouteAll();
	await page.keyboard.press('Escape');
	await expect(page).toHaveURL(/\/ui\/documents(\?.*)?$/);

	// Ctrl+Enter presses a dialog's main action, from its field.
	await page.goto('/ui/admin/master-data');
	await page.getByRole('button', { name: 'New contact' }).click();
	await page.getByRole('textbox', { name: 'Name' }).fill(NAME);
	await page.keyboard.press('ControlOrMeta+Enter');
	await expect(page.getByRole('dialog')).toBeHidden();
	await expect(page.getByText(NAME)).toBeVisible();
	await page.getByRole('button', { name: `Edit ${NAME}` }).click();
	await page.getByRole('button', { name: `Delete “${NAME}”` }).click();
	// Once the question has the focus: the key acts in the layer the focus is in.
	await expect
		.poll(() =>
			page.evaluate(() => document.activeElement?.closest('[role="alertdialog"]') !== null)
		)
		.toBe(true);
	await page.keyboard.press('ControlOrMeta+Enter');
	await expect(page.getByText(NAME)).toHaveCount(0);

	// Switched off, a single key does nothing, and the dialog says so.
	await page.goto('/ui/settings?tab=profile');
	const toggle = page.getByRole('switch', { name: 'Shortcuts of a single key' });
	await toggle.click();
	await expect(toggle).toHaveAttribute('aria-checked', 'false');
	await page.locator('body').click({ position: { x: 1, y: 1 } });
	// Each key reaches the page, after its handlers, and none of them takes it.
	await page.evaluate(() => {
		const heard: string[] = [];
		Object.assign(window, { heard });
		window.addEventListener('keydown', (event) =>
			heard.push(`${event.key} ${event.defaultPrevented ? 'taken' : 'left'}`)
		);
	});
	await page.keyboard.press('g');
	await page.keyboard.press('i');
	await page.keyboard.press('?');
	await expect
		.poll(() => page.evaluate(() => (window as unknown as { heard: string[] }).heard))
		.toEqual(['g left', 'i left', '? left']);
	await expect(page).toHaveURL(/\/ui\/settings/);
	await expect(dialog).toBeHidden();
	await page.getByRole('button', { name: 'Show all keyboard shortcuts' }).click();
	await expect(
		dialog.getByText('Shortcuts of a single key are off.', { exact: false })
	).toBeVisible();

	expect(problems).toEqual([]);
});
