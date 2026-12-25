// What the build holds, as the API serves it: the policy its workers run under, and the licences of
// what it carries.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { expect } from '@playwright/test';
import { seenArchived, signIn, test } from './fixtures.ts';

const NAME = `e2e-build-${Date.now()}`;

let documents: string[] = [];

test.beforeAll(async ({ admin }) => {
	documents = await admin.uploadProcessed(NAME);
});

test.afterAll(async ({ admin }) => admin.discardDocuments(...documents));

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
