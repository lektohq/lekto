// The rule builder against a real API: a nested rule is built, checked before saving, saved
// switched off, dry-run on an existing document, switched on and applied (the link keeps the
// application), changed and left paused, read in an earlier version, opened and saved again
// unchanged (no new version), and deleted.
import { watch } from './watch.ts';
import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';

const ADMIN = process.env.LEKTO_ADMIN_USERNAME ?? 'admin';
const ADMIN_PASSWORD = process.env.LEKTO_ADMIN_PASSWORD ?? '';
const NAME = `e2e-rule-${Date.now()}`;
const PDF = `%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj
trailer<</Root 1 0 R>>
%%EOF
% ${NAME}`;

let api: APIRequestContext;
let csrf = '';
const created: { contact: string; tag: string; document: string; rule: string } = {
	contact: '',
	tag: '',
	document: '',
	rule: ''
};

async function call(method: 'post' | 'patch' | 'delete', path: string, data?: object) {
	const response = await api[method](`/api/v1${path}`, {
		headers: { 'X-CSRF-Token': csrf },
		data
	});
	expect(response.ok(), await response.text()).toBe(true);
	return response.status() === 204 ? null : await response.json();
}

test.beforeAll(async ({ playwright, baseURL }) => {
	// Without OCR programs the document turns red only after the node's retries.
	test.setTimeout(240_000);
	api = await playwright.request.newContext({ baseURL });
	const login = await api.post('/api/v1/auth/login', {
		data: { username: ADMIN, password: ADMIN_PASSWORD }
	});
	expect(login.status(), await login.text()).toBe(200);
	csrf = ((await login.json()) as { csrf_token: string }).csrf_token;
	created.contact = (await call('post', '/contacts', { name: `${NAME} contact` })).id;
	created.tag = (await call('post', '/tags', { name: `${NAME} tag` })).id;
	const upload = await api.post('/api/v1/documents', {
		headers: { 'X-CSRF-Token': csrf },
		multipart: {
			file: { name: `${NAME}.pdf`, mimeType: 'application/pdf', buffer: Buffer.from(PDF) }
		}
	});
	expect(upload.status(), await upload.text()).toBe(202);
	created.document = (await upload.json()).id;
	// Out of processing (green, yellow or red, depending on the services), then the contact.
	await expect
		.poll(
			async () => (await (await api.get(`/api/v1/documents/${created.document}`)).json()).lane,
			{ timeout: 200_000 }
		)
		.not.toBeNull();
	await call('patch', `/documents/${created.document}`, { contact_id: created.contact });
});

test.afterAll(async () => {
	if (!api) return;
	// The rule too, where the test stopped before deleting it (WT2-10).
	if (created.rule) {
		await api.delete(`/api/v1/rules/${created.rule}`, { headers: { 'X-CSRF-Token': csrf } });
	}
	if (created.document) await call('delete', `/documents/${created.document}`).catch(() => {});
	if (created.tag) await call('delete', `/tags/${created.tag}`).catch(() => {});
	if (created.contact) await call('delete', `/contacts/${created.contact}`).catch(() => {});
	await api.dispose();
});

/** Choose `value` in a `Select`: on the desktop a popover of options, each with its value. */
async function choose(field: Locator, value: string) {
	await field.click();
	await field.page().locator(`[role="option"][data-value="${value}"]`).click();
	await closed(field.page());
}

/** Choose the option labelled `label` in a `Select`. */
async function chooseLabel(field: Locator, label: string) {
	await field.click();
	await field.page().getByRole('option', { name: label, exact: true }).click();
	await closed(field.page());
}

/** Until the chosen popover has left: while it fades out its options are still there, and the
 * next `Select` would find two of the same value. */
async function closed(page: Page) {
	await expect(page.getByRole('listbox')).toHaveCount(0);
}

/** Add an action of `label` through the menu of "Add action". */
async function addAction(page: Page, label: string) {
	await page.getByRole('button', { name: 'Add action' }).click();
	await page.getByRole('menuitem', { name: label, exact: true }).click();
}

async function signIn(page: Page) {
	await page.goto('/ui/login');
	await page.getByLabel('Username').fill(ADMIN);
	await page.getByLabel('Password').fill(ADMIN_PASSWORD);
	await page.getByRole('button', { name: 'Sign in' }).click();
	await page.waitForURL('**/ui/');
}

test('a rule is built, dry-run, applied, changed and deleted', async ({ page }) => {
	const problems = watch(page, [
		{ url: /\/api\/v1\/rules\/[^/]+$/, why: 'the switch the test refuses (404)' }
	]);
	await signIn(page);

	await page.goto('/ui/rules');
	// The one in the head: without rules the empty list offers a second one.
	await page.getByRole('link', { name: 'New rule' }).first().click();
	await expect(page.getByRole('heading', { name: 'New rule', level: 1 })).toBeVisible();

	// Checked before saving: no name, no value, no action.
	await page.getByRole('button', { name: 'Save and see what it does' }).click();
	await expect(page.getByText('Give the rule a name.')).toBeVisible();
	await expect(page.getByText('Add at least one action.')).toBeVisible();

	await page.getByRole('textbox', { name: 'Name', exact: true }).fill(NAME);
	const root = page.getByRole('group', { name: 'Conditions' });
	// All of: channel is one of web, and a group (any): contact is ours, or text contains NAME.
	await choose(root.getByRole('combobox', { name: 'Subject' }).first(), 'channel');
	await choose(root.getByRole('combobox', { name: 'Comparison' }).first(), 'in');
	await root.getByRole('group', { name: 'Value' }).getByLabel('Web', { exact: true }).check();
	await root.getByRole('button', { name: 'Add group' }).last().click();
	const group = root.getByRole('group', { name: 'Group' });
	await choose(group.getByRole('combobox', { name: 'Subject' }), 'contact');
	await chooseLabel(group.getByRole('combobox', { name: 'Value' }), `${NAME} contact`);
	await group.getByRole('button', { name: 'Add condition' }).click();
	await choose(group.getByRole('combobox', { name: 'Subject' }).last(), 'text');
	await group.getByRole('textbox', { name: 'Value' }).last().fill(NAME);
	await addAction(page, 'Add tags');
	// The tags of an action come from the tag picker, as at a document.
	await page.getByRole('button', { name: 'Add a tag' }).click();
	const picker = page.getByRole('dialog', { name: 'Tags' });
	await picker.getByRole('checkbox', { name: `${NAME} tag` }).check();
	await picker.getByRole('button', { name: 'Done' }).click();
	let previews = 0;
	page.on('request', (request) => {
		if (request.url().endsWith('/apply/preview')) previews++;
	});
	await page.getByRole('button', { name: 'Save and see what it does' }).click();

	// Saved switched off; the dry run shows the document, chosen.
	await page.waitForURL(/\/ui\/rules\/[^/]+\/apply\?saved=1$/);
	const ruleUrl = page.url().replace(/\/apply\?saved=1$/, '');
	created.rule = ruleUrl.split('/').pop()!;
	await expect(page.getByRole('link', { name: `${NAME}` }).first()).toBeVisible();
	await expect(page.getByRole('checkbox', { name: `Apply to ${NAME}` })).toBeChecked();
	expect(previews).toBe(1);
	await page.getByRole('button', { name: 'Activate and apply', exact: true }).click();
	// The bar follows the application; the link keeps it.
	await expect(page.getByText('1 changed, 0 unchanged, 0 skipped.').first()).toBeVisible({
		timeout: 30_000
	});
	await expect(page).toHaveURL(/\/apply\?application=[^&]+$/);
	await page.reload();
	// The bar says it (and its region for screen readers once more, unseen).
	await expect(
		page.getByRole('region', { name: 'Done' }).getByText('1 changed, 0 unchanged, 0 skipped.')
	).toBeVisible();
	const document = await (await api.get(`/api/v1/documents/${created.document}`)).json();
	expect(document.tag_ids).toContain(created.tag);

	// Switched on, version 1; a change makes version 2 and switches it off until decided.
	await page.goto(ruleUrl);
	await expect(page.getByRole('switch', { name: `Pause ${NAME}` })).toBeChecked();
	await expect(page.getByRole('link', { name: 'Dry run', exact: true })).toBeVisible();
	await page.getByRole('link', { name: 'Edit' }).click();
	await page.getByRole('textbox', { name: 'Name', exact: true }).fill(`${NAME} v2`);
	await page.getByRole('button', { name: 'Save and see what it does' }).click();
	await page.waitForURL(/\/apply\?saved=1$/);
	// Left paused: back to the rule without applying.
	await page.getByRole('link', { name: `${NAME} v2`, exact: true }).click();
	await expect(page.getByRole('switch', { name: `Activate ${NAME} v2` })).not.toBeChecked();
	await expect(page.getByRole('link', { name: 'Version 2' })).toBeVisible();

	// A refused switch stays as the rule is; the refusal reads in the user's words, as the API
	// sends it with its reason (WT2-02).
	await page.route('**/api/v1/rules/*', (route) =>
		route.request().method() === 'PATCH'
			? route.fulfill({
					status: 404,
					contentType: 'application/problem+json',
					body: JSON.stringify({
						type: 'about:blank',
						title: 'Not Found',
						status: 404,
						detail: `tag ${created.tag} not found`,
						reason: { code: 'not_found', params: { kind: 'tag', id: created.tag } }
					})
				})
			: route.fallback()
	);
	await page.getByRole('switch', { name: `Activate ${NAME} v2` }).click();
	await expect(page.getByText(`Tag ${created.tag} was not found.`)).toBeVisible();
	await expect(page.getByRole('switch', { name: `Activate ${NAME} v2` })).not.toBeChecked();
	await page.unroute('**/api/v1/rules/*');

	// Version 1 reads as it was.
	await page.getByRole('link', { name: 'Version 1' }).click();
	await expect(page.getByRole('heading', { name: `${NAME}, version 1` })).toBeVisible();
	await expect(page.getByText(`Contact is ${NAME} contact`)).toBeVisible();

	// The builder gives an unchanged rule back unchanged: saving makes no version.
	await page.goto(`${ruleUrl}/edit`);
	await page.getByRole('button', { name: 'Save and see what it does' }).click();
	await page.waitForURL(ruleUrl);
	await expect(page.getByRole('link', { name: 'Version 3' })).toHaveCount(0);

	// Deleted: gone from the list.
	await page.getByRole('button', { name: `Delete “${NAME} v2”` }).click();
	await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
	await page.waitForURL('**/ui/rules');
	await expect(page.getByText(`${NAME} v2`)).toHaveCount(0);

	expect(problems).toEqual([]);
});
