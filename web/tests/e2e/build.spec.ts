// What the build holds, as the API serves it: the policies the page and its workers run under, the
// files loaded by their names, and the licences of what it carries.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { expect } from '@playwright/test';
import { seenArchived, signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-build-${Date.now()}`;

let documents: string[] = [];

test.beforeAll(async ({ admin }) => {
	documents = await admin.uploadProcessed(NAME);
});

test.afterAll(async ({ admin }) => admin.discardDocuments(...documents));

test('the page runs what comes from this site only', async ({ page }) => {
	await page.goto('/ui/login');
	const policy = await page
		.locator('meta[http-equiv="content-security-policy"]')
		.getAttribute('content');
	// Beside them the hash of the script that starts the app.
	const allowed = policy?.replace(/ 'sha256-[^']+'/g, '').split('; ');
	expect(allowed?.sort()).toEqual([
		"base-uri 'self'",
		"connect-src 'self'",
		"default-src 'self'",
		"font-src 'self'",
		"form-action 'self'",
		"img-src 'self'",
		"object-src 'none'",
		"script-src 'self'",
		"style-src 'self'",
		"style-src-attr 'unsafe-inline'",
		"worker-src 'self'"
	]);
	// `lib/app-update.ts` alone registers the service worker.
	expect(await page.content()).not.toContain('serviceWorker');
});

test('the worker that reads a PDF reaches this site only, and runs its decoders', async ({
	page
}) => {
	const reached: string[] = [];
	const elsewhere = createServer((request, response) => {
		reached.push(request.url ?? '');
		response.setHeader('access-control-allow-origin', '*').end();
	});
	await new Promise<void>((done) => elsewhere.listen(0, '127.0.0.1', done));
	const { port } = elsewhere.address() as AddressInfo;

	await signIn(page);
	await seenArchived(page, documents);
	const started = page.waitForEvent('worker');
	await page.goto(`/ui/documents/${documents[0]}`);
	const worker = await started;
	const send = (url: string) =>
		fetch(url).then(
			() => 'sent',
			() => 'refused'
		);
	const outside = await worker.evaluate(send, `http://127.0.0.1:${port}/`);
	const here = await worker.evaluate(
		send,
		new URL('/ui/pdfjs/wasm/openjpeg.wasm', page.url()).href
	);
	elsewhere.close();
	expect({ outside, here, reached }).toEqual({ outside: 'refused', here: 'sent', reached: [] });

	// An empty module of WebAssembly.
	const compiled = worker.evaluate(() =>
		WebAssembly.compile(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0])).then(() => true)
	);
	expect(await compiled).toBe(true);
});

test('the icons of a page come in one file', async ({ page }) => {
	const scripts: Promise<string>[] = [];
	page.on('response', (response) => {
		if (response.url().endsWith('.js')) scripts.push(response.text());
	});
	await signIn(page);
	await page.waitForLoadState('networkidle');
	// The lines of an icon, as the build writes them.
	const icon = /\[[`"']path[`"'],\{d:/;
	expect((await Promise.all(scripts)).filter((text) => icon.test(text)).length).toBe(1);
});

test('the documentation of the API has its script and style', async ({ page }) => {
	const problems = watch(page);
	// The API writes the description once it is first asked for, which takes a busy one a while.
	const described = page.waitForResponse((response) => response.url().endsWith('/openapi.json'));
	await page.goto('/api/v1/docs');
	await (await described).finished();
	await expect(page.getByRole('heading', { name: 'Lekto DMS API' })).toBeVisible();
	expect(problems).toEqual([]);
});

test('what it carries comes with its licence, and nothing that stays out', async ({ request }) => {
	for (const path of [
		'fonts/geist/LICENSE',
		'fonts/geist-mono/LICENSE',
		'pdfjs/cmaps/LICENSE',
		'pdfjs/iccs/LICENSE',
		'pdfjs/standard_fonts/LICENSE_FOXIT',
		'pdfjs/wasm/LICENSE_OPENJPEG',
		'swagger/LICENSE',
		'swagger/NOTICE',
		'swagger/swagger-ui-bundle.js.LICENSE.txt'
	]) {
		const text = await (await request.get(`/ui/${path}`)).text();
		// A path without a file gets the page.
		expect(text, path).not.toContain('<!doctype html>');
		expect(text.length, path).toBeGreaterThan(50);
	}
	// The sandbox of PDF.js for the scripts of a form.
	expect((await request.get('/ui/pdfjs/wasm/openjpeg.wasm')).status()).toBe(200);
	expect((await request.get('/ui/pdfjs/wasm/quickjs-eval.wasm')).status()).toBe(404);
});
