// What the service worker keeps (web/DESIGN.md, "App"): only the app's own files, never an answer
// of the API, and what is shared with the app for an hour.
import { describe, expect, it } from 'vitest';
import {
	appFiles,
	fittingFiles,
	groupShares,
	leftOut,
	ownerKey,
	pageFiles,
	pageKey,
	SHARE_HEADERS,
	shareAddress,
	SHARED_FOR_MS,
	SHARED_MAX_BYTES,
	SHARED_MAX_FILES,
	sharedKey,
	shareOf,
	sharePath,
	sharesToForget,
	shellPaths,
	strategy,
	unreachable
} from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';

const ORIGIN = 'https://lekto.example.org';
const SHELL = new Set(shellPaths(['favicon.svg', 'theme.js', 'manifest.webmanifest'], BASE));

function decide(path: string, init: { method?: string; mode?: string; origin?: string } = {}) {
	return strategy(
		{
			url: `${init.origin ?? ORIGIN}${path}`,
			method: init.method ?? 'GET',
			mode: init.mode ?? 'cors'
		},
		ORIGIN,
		BASE,
		SHELL
	);
}

describe('the service worker keeps only the app', () => {
	it.each([
		'/api/v1/documents',
		'/api/v1/documents/1/archive',
		'/api/v1/documents/1/pages/1',
		'/api/v1/auth/me',
		'/api/v1/events',
		'/api'
	])('never keeps %s', (path) => {
		expect(decide(path)).toBe('network');
		expect(decide(path, { mode: 'navigate' })).toBe('network');
	});

	it('leaves other methods and other sites alone', () => {
		expect(decide(`${BASE}/_app/immutable/entry/app.js`, { method: 'POST' })).toBe('network');
		expect(decide(`${BASE}/favicon.svg`, { origin: 'https://elsewhere.example' })).toBe('network');
		expect(decide('/elsewhere/page', { mode: 'navigate' })).toBe('network');
	});

	it('keeps the hashed files and the files of the shell', () => {
		expect(decide(`${BASE}/_app/immutable/chunks/Bx1y2z.js`)).toBe('file');
		expect(decide(`${BASE}/_app/immutable/assets/0.css`)).toBe('file');
		expect(decide(`${BASE}/favicon.svg`)).toBe('file');
		expect(decide(`${BASE}/manifest.webmanifest`)).toBe('file');
	});

	it('asks the network for the version, the worker and PDF.js', () => {
		expect(decide(`${BASE}/_app/version.json`)).toBe('network');
		expect(decide(`${BASE}/service-worker.js`)).toBe('network');
		expect(decide(`${BASE}/pdfjs/cmaps/Adobe-Japan1-UCS2.bcmap`)).toBe('network');
	});

	it('loads pages from the network, the kept page only without one', () => {
		expect(decide(`${BASE}/`, { mode: 'navigate' })).toBe('page');
		expect(decide(`${BASE}/documents/42`, { mode: 'navigate' })).toBe('page');
		expect(pageKey(BASE)).toBe(`${BASE}/`);
	});

	it('names the files of the shell below the base, without PDF.js', () => {
		expect(shellPaths(['favicon.svg', '/theme.js', 'pdfjs/wasm/openjpeg.wasm'], BASE)).toEqual([
			`${BASE}/favicon.svg`,
			`${BASE}/theme.js`
		]);
	});

	it('takes the files the page loads first from its links', () => {
		const page = `<link rel="icon" href="${BASE}/favicon.svg">
			<link href="${BASE}/_app/immutable/entry/start.CZ.js" rel="modulepreload">
			<link href="${BASE}/_app/immutable/assets/0.yn.css" rel="stylesheet">
			<link href="https://elsewhere.example/x.js" rel="modulepreload">`;
		expect(pageFiles(page, BASE)).toEqual([
			`${BASE}/_app/immutable/entry/start.CZ.js`,
			`${BASE}/_app/immutable/assets/0.yn.css`
		]);
	});

	it('keeps of what the page loaded only its own hashed files', () => {
		expect(
			appFiles(
				[
					`${ORIGIN}${BASE}/_app/immutable/nodes/3.js`,
					`${ORIGIN}/api/v1/documents/1/thumbnail`,
					`https://elsewhere.example${BASE}/_app/immutable/x.js`,
					'not a url'
				],
				ORIGIN,
				BASE
			)
		).toEqual([`${BASE}/_app/immutable/nodes/3.js`]);
	});
});

describe('a page while Lekto restarts behind a proxy', () => {
	// The worker serves the app's own page in place of a proxy's error page, as it does without a
	// connection.
	it('takes the answers of a proxy for a server that is not there', () => {
		expect([502, 503, 504].map((status) => unreachable(status))).toEqual([true, true, true]);
	});

	it('passes every other answer on', () => {
		expect([200, 304, 401, 403, 404].map((status) => unreachable(status))).toEqual(
			Array(5).fill(false)
		);
	});

	it("takes any other 5xx that is no JSON for the proxy, Lekto's own for Lekto's", () => {
		expect(unreachable(500, 'text/plain; charset=utf-8')).toBe(true);
		expect(unreachable(500, null)).toBe(true);
		expect(unreachable(500, 'application/problem+json')).toBe(false);
		expect(unreachable(404, 'text/plain')).toBe(false);
	});
});

describe('what is shared with the installed app', () => {
	it('keeps what is posted to the share target, nothing else that is posted', () => {
		expect(decide(sharePath(BASE), { method: 'POST', mode: 'navigate' })).toBe('share');
		expect(decide(`${BASE}/inbox`, { method: 'POST', mode: 'navigate' })).toBe('network');
		expect(decide('/api/v1/documents', { method: 'POST' })).toBe('network');
		expect(decide(sharePath(BASE), { mode: 'navigate' })).toBe('page');
	});

	it('names a share by a random id only', () => {
		const id = '0b6f1c1e-6a8a-4a3e-9d0a-3b8c2a1f4e55';
		expect(shareOf(sharedKey(BASE, id, 2), BASE)).toBe(id);
		expect(shareOf(ownerKey(BASE, id), BASE)).toBe(id);
		expect(shareOf(`${sharePath(BASE)}/${id}`, BASE)).toBeNull();
		expect(shareOf(`${sharePath(BASE)}/${id}/name`, BASE)).toBeNull();
		expect(shareOf(`${sharePath(BASE)}/Rechnung.pdf/2`, BASE)).toBeNull();
		expect(shareOf(`${BASE}/documents/${id}/2`, BASE)).toBeNull();
	});

	it('keeps of a share only the files that fit the limits of the device', () => {
		const many = Array.from({ length: SHARED_MAX_FILES + 5 }, () => ({ size: 1 }));
		expect(fittingFiles(many)).toHaveLength(SHARED_MAX_FILES);
		const big = [{ size: SHARED_MAX_BYTES - 10 }, { size: 20 }, { size: 5 }];
		// One too large for what is left is skipped; a smaller one after it still fits.
		expect(fittingFiles(big)).toEqual([big[0], big[2]]);
		const first = [{ size: SHARED_MAX_BYTES + 1 }, { size: 1 }, { size: 2 }];
		expect(fittingFiles(first)).toEqual([first[1], first[2]]);
	});

	it('names in the address of a share how many of its files were left out', () => {
		const id = '0b6f1c1e-6a8a-4a3e-9d0a-3b8c2a1f4e55';
		expect(shareAddress(BASE, id, 0)).toBe(`${sharePath(BASE)}?id=${id}`);
		expect(shareAddress(BASE, id, 3)).toBe(`${sharePath(BASE)}?id=${id}&left=3`);
		const left = (query: string) => leftOut(new URLSearchParams(query));
		expect(left(`id=${id}&left=3`)).toBe(3);
		for (const none of [`id=${id}`, 'left=0', 'left=-2', 'left=x', 'left=1e3', 'left=']) {
			expect(left(none), none).toBe(0);
		}
	});

	describe('goes again', () => {
		const now = 10 * SHARED_FOR_MS;
		const share = (id: string, age: number, files: number, bytes = files) => ({
			id,
			kept: now - age,
			files,
			bytes,
			owner: null as string | null
		});

		it('after its hour, then the oldest beyond the limits, never the newest', () => {
			const newest = 'new';
			const within = [share('old', SHARED_FOR_MS + 1, 1), share('a', 3, 10), share('new', 0, 10)];
			expect(sharesToForget(within, now, { newest })).toEqual(['old']);
			const full = [
				share('a', 30, 20),
				share('b', 20, 20),
				share('c', 10, 10),
				share('new', 0, 10)
			];
			expect(sharesToForget(full, now, { newest })).toEqual(['a']);
			const heavy = [share('a', 20, 1, SHARED_MAX_BYTES), share('new', 0, 1, 10)];
			expect(sharesToForget(heavy, now, { newest })).toEqual(['a']);
			// The newest stays even past the limits on its own; it took only what fits.
			const alone = [share('new', 0, SHARED_MAX_FILES + 1)];
			expect(sharesToForget(alone, now, { newest })).toEqual([]);
		});

		it('when someone else is signed in, not while nobody is', () => {
			const shares = [{ ...share('theirs', 3, 1), owner: 'u1' }, share('new', 0, 1)];
			expect(sharesToForget(shares, now, { user: 'u1' })).toEqual([]);
			expect(sharesToForget(shares, now, { user: 'u2' })).toEqual(['theirs']);
			expect(sharesToForget(shares, now)).toEqual([]);
		});

		it('once its files are gone', () => {
			expect(sharesToForget([share('empty', 3, 0)], now)).toEqual(['empty']);
		});
	});

	it('groups the kept files into shares, skipping one removed while it looked', () => {
		const now = 10 * SHARED_FOR_MS;
		const [older, newer] = [
			'5a0b6c1e-2d3f-4a5b-8c7d-9e0f1a2b3c4d',
			'6a0b6c1e-2d3f-4a5b-8c7d-9e0f1a2b3c4d'
		];
		const entry = (path: string, kept: number | null, size = 10) => ({
			request: path,
			path,
			headers:
				kept === null
					? null
					: new Headers({ [SHARE_HEADERS.kept]: String(kept), [SHARE_HEADERS.size]: String(size) })
		});
		const entries = [
			entry(sharedKey(BASE, older, 0), now - 5),
			// Uploaded, and so removed, between listing the cache and reading this file.
			entry(sharedKey(BASE, older, 1), null),
			entry(sharedKey(BASE, older, 2), now - 5, 30),
			{
				...entry(ownerKey(BASE, older), null),
				headers: new Headers({ [SHARE_HEADERS.owner]: 'u1' })
			},
			entry(sharedKey(BASE, newer, 0), now),
			entry(`${BASE}/elsewhere`, now)
		];
		const shares = groupShares(entries, BASE);
		expect(shares.get(older)).toEqual({
			share: { id: older, kept: now - 5, files: 2, bytes: 40, owner: 'u1' },
			files: [sharedKey(BASE, older, 0), sharedKey(BASE, older, 2)],
			note: ownerKey(BASE, older)
		});
		expect(shares.get(newer)).toEqual({
			share: { id: newer, kept: now, files: 1, bytes: 10, owner: null },
			files: [sharedKey(BASE, newer, 0)],
			note: null
		});
		// The older share keeps its other files; an address of no share is one of its own.
		const found = [...shares.values()].map(({ share }) => share);
		expect(sharesToForget(found, now, { newest: newer })).toEqual([]);
		const stray = groupShares(
			[{ ...entry(`${BASE}/elsewhere`, null), headers: new Headers() }],
			BASE
		);
		const strays = [...stray.values()].map(({ share }) => share);
		expect(sharesToForget(strays, now)).toEqual([`${BASE}/elsewhere`]);
	});
});
