// What the specs share: the admin of the test instance, at its API and in its UI, and documents of
// their own, out of processing. A spec imports `test` from here instead of Playwright.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { expect, test as base, type APIRequestContext, type Page } from '@playwright/test';

const ADMIN = process.env.LEKTO_ADMIN_USERNAME ?? 'admin';
const ADMIN_PASSWORD = process.env.LEKTO_ADMIN_PASSWORD ?? '';

/** How long the worker may take with the documents of a spec, and the hook that waits for it. */
const PROCESSED_MS = 200_000;
const HOOK_MS = 240_000;

/** A PDF of one empty page; `mark` makes each one a file of its own. */
const pdf = (mark: string) => `%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj
trailer<</Root 1 0 R>>
%%EOF
% ${mark}`;

/** The API as one user has it who signed in there. */
export class Api {
	private constructor(
		private readonly request: APIRequestContext,
		private readonly headers: Record<string, string>
	) {}

	static async signIn(
		request: APIRequestContext,
		username = ADMIN,
		password = ADMIN_PASSWORD
	): Promise<Api> {
		const login = await request.post('/api/v1/auth/login', { data: { username, password } });
		expect(login.status(), await login.text()).toBe(200);
		const { csrf_token } = (await login.json()) as { csrf_token: string };
		return new Api(request, { 'X-CSRF-Token': csrf_token });
	}

	/** The answer to a request below `/api/v1`, which has to succeed; null without one. */
	async call(method: 'get' | 'post' | 'put' | 'patch' | 'delete', path: string, data?: object) {
		const response = await this.request[method](`/api/v1${path}`, { headers: this.headers, data });
		expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true);
		return response.status() === 204 ? null : await response.json();
	}

	/** Deletes what a spec made, if it got so far (`id`). `gone` after a test that has passed and
	 * deletes it itself: then there is nothing left to delete. */
	async discard(path: string, id: string, gone = false): Promise<void> {
		if (!id) return;
		const answer = await this.request.delete(`/api/v1${path}/${id}`, { headers: this.headers });
		const what = `delete ${path}/${id}${gone ? ', which the test deleted' : ''}`;
		const expected = gone ? [404] : [204, 404];
		expect(expected, `${what}: ${await answer.text()}`).toContain(answer.status());
	}

	/** Deletes documents a spec uploaded: into the trash, then out of it for good, so that nothing
	 * they carry stays in use. */
	async discardDocuments(...ids: string[]): Promise<void> {
		for (const id of ids) {
			await this.discard('/documents', id);
			await this.discard('/documents/trash', id);
		}
	}

	/** Uploads a document under each name and waits until all are out of processing (green, yellow
	 * or red, depending on the services): their ids. For a `beforeAll`, which it gives the time. */
	async uploadProcessed(...names: string[]): Promise<string[]> {
		base.setTimeout(HOOK_MS);
		const ids: string[] = [];
		for (const name of names) {
			const upload = await this.request.post('/api/v1/documents', {
				headers: this.headers,
				multipart: {
					file: { name: `${name}.pdf`, mimeType: 'application/pdf', buffer: Buffer.from(pdf(name)) }
				}
			});
			expect(upload.status(), await upload.text()).toBe(202);
			ids.push(((await upload.json()) as { id: string }).id);
		}
		for (const id of ids) {
			await expect
				.poll(async () => (await this.call('get', `/documents/${id}`)).lane, {
					timeout: PROCESSED_MS
				})
				.not.toBeNull();
		}
		return ids;
	}
}

/** Playwright's `test` with `admin`, the API as the admin of the instance has it: one for all
 * tests and hooks of a worker. */
export const test = base.extend<object, { admin: Api }>({
	admin: [
		async ({ playwright }, use, { project }) => {
			const request = await playwright.request.newContext({ baseURL: project.use.baseURL });
			await use(await Api.signIn(request));
			await request.dispose();
		},
		{ scope: 'worker' }
	]
});

/** Signs in as the admin in the UI, whatever its language, up to the overview. */
export async function signIn(page: Page): Promise<void> {
	await page.goto('/ui/login');
	await page.locator('input[autocomplete="username"]').fill(ADMIN);
	await page.locator('input[type="password"]').fill(ADMIN_PASSWORD);
	await page.keyboard.press('Enter');
	await page.waitForURL('**/ui/');
}

/** What a test deletes in the UI is gone: from the page, and from what the API lists at `path`. The
 * page alone says little: a list that loads shows no name either. */
export async function expectDeleted(
	page: Page,
	admin: Api,
	path: string,
	name: string
): Promise<void> {
	await expect(page.getByText(name)).toHaveCount(0);
	const listed = (await admin.call('get', path)) as { name: string }[];
	const names = listed.map((entry) => entry.name);
	expect(names, `still listed at ${path}`).not.toContain(name);
}

/** The documents `shown` as the browser sees them once they have an archive: the OCR node done,
 * the page of each counted and drawn (empty), the original served as the archive. */
export async function seenArchived(page: Page, shown: (string | null)[]) {
	const ids = shown.join('|');
	await page.route(new RegExp(`/api/v1/documents/(${ids})$`), async (route) => {
		if (route.request().method() !== 'GET') return route.fallback();
		const response = await route.fetch();
		const found = (await response.json()) as {
			page_count: number | null;
			processing: { nodes: { node: string; status: string; outcome: string | null }[] };
		};
		found.page_count ??= 1;
		found.processing.nodes = found.processing.nodes.map((state) =>
			state.node === 'ocr' ? { ...state, status: 'done', outcome: 'ok' } : state
		);
		await route.fulfill({ response, json: found });
	});
	await page.route(new RegExp(`/api/v1/documents/(${ids})/pages/1$`), (route) =>
		route.fulfill({
			contentType: 'image/svg+xml',
			body: '<svg xmlns="http://www.w3.org/2000/svg" width="210" height="297" />'
		})
	);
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
