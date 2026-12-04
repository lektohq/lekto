// The installed app (web/DESIGN.md, "App"): what the service worker keeps (only the app's own
// files, never an answer of the API), the manifest, its icons, and the colour of the bars from
// the tokens.
import { describe, expect, it } from 'vitest';
import css from '../src/app.css?raw';
import html from '../src/app.html?raw';
import themeScript from '../static/theme.js?raw';
import workerSource from '../src/service-worker/index.ts?raw';
import manifestText from '../static/manifest.webmanifest?raw';
import {
	appFiles,
	belongsTo,
	fittingFiles,
	groupShares,
	isShareId,
	leftOut,
	pageFiles,
	pageKey,
	SHARED_FOR_MS,
	SHARED_MAX_BYTES,
	SHARED_MAX_FILES,
	shareAddress,
	sharedKey,
	shareOf,
	sharePath,
	sharesToForget,
	shellPaths,
	strategy,
	unreachable
} from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import { ACCEPT, skipReason } from '#lib/intake.ts';
import { THEME_COLORS } from '#lib/theme-color.ts';

const sources = import.meta.glob<string>('/src/**/*.svelte', {
	query: '?raw',
	import: 'default',
	eager: true
});
const ORIGIN = 'https://lekto.example.org';
const SHELL = new Set(shellPaths(['favicon.svg', 'theme.js', 'manifest.webmanifest'], BASE));
const icons = import.meta.glob<string>('/static/*.png', {
	query: '?inline',
	import: 'default',
	eager: true
});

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

/** The light and the dark value of a token in app.css. */
function token(name: string): [string, string] {
	const values = [...css.matchAll(new RegExp(`--${name}:\\s*([^;]+);`, 'g'))].map((m) =>
		m[1].trim()
	);
	return [values[0], values[1]];
}

/** Width and height of a PNG given as a data URL. */
function pngSize(dataUrl: string): [number, number] {
	const bytes = Uint8Array.from(atob(dataUrl.split(',')[1]), (c) => c.charCodeAt(0));
	const view = new DataView(bytes.buffer);
	return [view.getUint32(16), view.getUint32(20)];
}

describe('a page while Lekto restarts behind a proxy', () => {
	// WM-01: the proxy's error page has no way back in the installed app; the worker serves the
	// app's own page instead, as it does without a connection.
	it('takes the answers of a proxy for a server that is not there', () => {
		expect([502, 503, 504].map((status) => unreachable(status))).toEqual([true, true, true]);
	});

	it('passes every other answer on', () => {
		expect([200, 304, 401, 403, 404].map((status) => unreachable(status))).toEqual(
			Array(5).fill(false)
		);
	});

	it("takes any other 5xx that is no JSON for the proxy, Lekto's own for Lekto's", () => {
		// Traefik answers a plain "Internal Server Error" while its service is empty.
		expect(unreachable(500, 'text/plain; charset=utf-8')).toBe(true);
		expect(unreachable(500, null)).toBe(true);
		expect(unreachable(500, 'application/problem+json')).toBe(false);
		expect(unreachable(404, 'text/plain')).toBe(false);
	});
});

describe('the manifest', () => {
	const manifest = JSON.parse(manifestText) as {
		id: string;
		start_url: string;
		scope: string;
		display: string;
		background_color: string;
		theme_color: string;
		icons: { src: string; sizes: string; type: string; purpose: string }[];
	};

	it('starts the app below the base and keeps the sign-in by a provider in it', () => {
		expect(manifest.id).toBe(`${BASE}/`);
		expect(manifest.start_url).toBe(`${BASE}/`);
		// The answer of OpenID Connect comes back below /api: it stays in the app.
		expect(manifest.scope).toBe('/');
		expect(manifest.display).toBe('standalone');
	});

	it('takes its colours from the tokens', () => {
		expect(manifest.background_color).toBe(token('background')[0]);
		expect(manifest.theme_color).toBe(THEME_COLORS.light);
	});

	it('names icons that exist in the sizes it says, one of them maskable', () => {
		for (const icon of manifest.icons) {
			expect(icon.src.startsWith(`${BASE}/`)).toBe(true);
			const file = `/static/${icon.src.slice(BASE.length + 1)}`;
			if (icon.type === 'image/png') {
				const [width, height] = icon.sizes.split('x').map(Number);
				expect(icons[file], file).toBeDefined();
				expect(pngSize(icons[file])).toEqual([width, height]);
			}
		}
		expect(manifest.icons.some((icon) => icon.purpose === 'maskable')).toBe(true);
		expect(manifest.icons.some((icon) => icon.sizes === '512x512' && icon.purpose === 'any')).toBe(
			true
		);
	});

	it('is linked from the page with the colour of the bars', () => {
		expect(html).toContain('rel="manifest" href="%sveltekit.assets%/manifest.webmanifest"');
		expect(html).toContain(`<meta name="theme-color" content="${THEME_COLORS.light}" />`);
	});
});

describe('the colour of the bars', () => {
	it("is the header's ground, light and dark", () => {
		expect([THEME_COLORS.light, THEME_COLORS.dark]).toEqual(token('card'));
	});

	it('is set before the first paint with the same values', () => {
		expect(themeScript).toContain(`'${THEME_COLORS.dark}'`);
		expect(themeScript).toContain(`'${THEME_COLORS.light}'`);
	});
});

describe('the start without browser storage', () => {
	/** `theme.js` run in a window whose storage is the given property, as the browser has it. */
	function start(storage: PropertyDescriptor): Window {
		const window = { matchMedia: () => ({ matches: false }) } as unknown as Window;
		Object.defineProperty(window, 'localStorage', { ...storage, configurable: true });
		const document = {
			documentElement: { classList: { toggle: () => true }, style: {} },
			querySelector: () => null
		};
		new Function('window', 'document', themeScript)(window, document);
		return window;
	}

	const BLOCKED = {
		get() {
			throw new DOMException('The operation is insecure.', 'SecurityError');
		}
	};

	// mode-watcher and Paraglide read it unguarded: without one, the page stayed white (WK-01).
	it.each([
		['blocked site data', BLOCKED],
		['no DOM storage', { value: null }]
	])('finds one in memory with %s', (_, storage) => {
		const { localStorage } = start(storage);
		expect(localStorage.getItem('mode-watcher-mode')).toBeNull();
		localStorage.setItem('PARAGLIDE_LOCALE', 'de');
		localStorage.setItem('mode-watcher-mode', 'dark');
		expect(localStorage.getItem('PARAGLIDE_LOCALE')).toBe('de');
		expect([localStorage.length, localStorage.key(1), localStorage.key(2)]).toEqual([
			2,
			'mode-watcher-mode',
			null
		]);
		localStorage.removeItem('PARAGLIDE_LOCALE');
		expect(localStorage.getItem('PARAGLIDE_LOCALE')).toBeNull();
		localStorage.clear();
		expect(localStorage.length).toBe(0);
	});

	it("keeps the browser's own storage", () => {
		const own = { getItem: () => 'light' };
		expect(start({ value: own }).localStorage).toBe(own);
	});
});

describe('the safe areas of the installed app', () => {
	it('reaches under the notch and the home indicator', () => {
		expect(html).toContain('viewport-fit=cover');
	});

	it('shrinks with the keyboard of Android rather than standing under it (WM-K03)', () => {
		expect(html).toContain('interactive-widget=resizes-content');
	});

	// A surface that covers the whole phone screen or stands at its bottom edge keeps the insets
	// free: full-screen editors, bars stuck to the bottom, sheets from below, fixed buttons, and
	// a sheet from the right, which is the whole screen on a phone (the Beam, the template editor).
	const EDGE =
		/\bh-dvh max-h-dvh\b|\bsticky bottom-0\b|\bfixed\b[^'"]*\bbottom-|data-\[side=bottom\]:inset-x-0|data-\[side=right\]:w-full/;

	const atEdge = Object.entries(sources).filter(([, source]) => EDGE.test(source));

	it('finds the surfaces at the edge at all: an each over none would test nothing', () => {
		expect(atEdge.length).toBeGreaterThan(5);
	});

	it.each(atEdge)('%s keeps the safe area free', (_, source) => {
		expect(source).toContain('env(safe-area-inset-');
	});
});

describe('the safe areas beside the notch, a phone held sideways (WM-07)', () => {
	const sheet = sources['/src/lib/components/ui/sheet/sheet-content.svelte'];

	it('keeps a sheet clear of the sides it touches', () => {
		// From below (and from the top) both sides, from the right the right, from the left the
		// left; its X stands off the right edge with it.
		for (const padding of [
			'data-[side=bottom]:pl-[env(safe-area-inset-left)]',
			'data-[side=bottom]:pr-[env(safe-area-inset-right)]',
			'data-[side=top]:pl-[env(safe-area-inset-left)]',
			'data-[side=top]:pr-[env(safe-area-inset-right)]',
			'data-[side=right]:pr-[env(safe-area-inset-right)]',
			'data-[side=left]:pl-[env(safe-area-inset-left)]'
		])
			expect(sheet).toContain(padding);
		expect(sheet).toContain('right-[calc(0.75rem+env(safe-area-inset-right))]');
	});

	it('gives a sheet its own padding at a side only by the side, which else loses to the sheet’s', () => {
		// `pr-4` on a sheet from the right would lose to `data-[side=right]:pr-[env(…)]`: no
		// padding at all on a phone held upright.
		const plain =
			/<Sheet\.Content\b[^>]*\bside="right"[^>]*class="[^"]*(?<![\w\]:-])p[rx]?-(?:\d|\[)/;
		expect(
			Object.entries(sources)
				.filter(([, source]) => plain.test(source))
				.map(([path]) => path)
		).toEqual(['/src/lib/components/AppShell.svelte']);
		// The menu's sheet pads all round (`p-4`) and says its right side by the side.
		expect(sources['/src/lib/components/AppShell.svelte']).toContain(
			'data-[side=right]:pr-[max(1rem,env(safe-area-inset-right))]'
		);
	});

	it('keeps the way to the top and the toasts clear of the right edge', () => {
		expect(sources['/src/lib/components/ToTop.svelte']).toContain(
			'right-[max(1.75rem,calc(env(safe-area-inset-right)+0.75rem))]'
		);
		const layout = sources['/src/routes/+layout.svelte'];
		expect(layout).toMatch(/\boffset=\{\{[^}]*env\(safe-area-inset-right\)[^}]*\}\}/);
		expect(layout).toMatch(/\bmobileOffset=\{\{[^}]*env\(safe-area-inset-right\)[^}]*\}\}/);
	});
});

describe('where the toasts stand (DESIGN.md, "Alerts")', () => {
	const layout = sources['/src/routes/+layout.svelte'];

	it('puts them at the top in the middle, where no action stands', () => {
		expect(layout).toMatch(/<Toaster\b[^>]*\bposition="top-center"/);
	});

	it('keeps them below the header, its 64 px and its line, on a phone too', () => {
		expect(layout).toMatch(
			/\boffset=\{\{\s*top: 'calc\(65px \+ 12px \+ env\(safe-area-inset-top\)\)'/
		);
		expect(layout).toMatch(
			/\bmobileOffset=\{\{\s*top: 'calc\(65px \+ 8px \+ env\(safe-area-inset-top\)\)'/
		);
		expect(sources['/src/lib/components/AppShell.svelte']).toMatch(
			/<header class="sticky top-0 z-40 border-b bg-card">\s*(?:<!--[\s\S]*?-->\s*)?<div class="flex h-16\b/
		);
	});

	it('leaves out the toast where what was made stands where the person acted', () => {
		// A contact, type or tag made for a picker stands in the picker (`MasterDataCreate`).
		expect(sources['/src/lib/components/MasterDataCreate.svelte']).not.toMatch(/toast\.success\(/);
	});
});

describe('the number on the app’s icon (WM-05)', () => {
	it('is the caller’s own inbox, and the stale notification goes with it', () => {
		const layout = sources['/src/routes/(app)/+layout.svelte'];
		expect(layout).toContain('setAppBadge(inbox.own)');
		expect(layout).not.toMatch(/setAppBadge\(inbox\.summary/);
		expect(layout).toMatch(/inbox\.own === 0\) void closeWaiting\(\)/);
	});
});

describe('a tap on a notification (WM-04)', () => {
	it('asks the open app to go there before any address is loaded', () => {
		// `navigate()` starts the app anew: only for a window that did not answer.
		const asks = workerSource.indexOf('await askToOpen(app, url)');
		const loads = workerSource.indexOf('app.navigate(url)');
		expect(asks).toBeGreaterThan(-1);
		expect(loads).toBeGreaterThan(asks);
		expect(workerSource.match(/\.navigate\(/g)).toHaveLength(1);
	});

	it('is heard by the app from its start', () => {
		expect(sources['/src/routes/+layout.svelte']).toMatch(/answerOpen\(BASE, /);
	});
});

describe('sharing with the installed app', () => {
	const manifest = JSON.parse(manifestText) as {
		share_target: {
			action: string;
			method: string;
			enctype: string;
			params: { files: { name: string; accept: string[] }[] };
		};
	};

	it('keeps what is posted to the share target, nothing else that is posted', () => {
		expect(decide(sharePath(BASE), { method: 'POST', mode: 'navigate' })).toBe('share');
		expect(decide(`${BASE}/inbox`, { method: 'POST', mode: 'navigate' })).toBe('network');
		expect(decide('/api/v1/documents', { method: 'POST' })).toBe('network');
		expect(decide(sharePath(BASE), { mode: 'navigate' })).toBe('page');
	});

	it('names a share by a random id only', () => {
		const id = '0b6f1c1e-6a8a-4a3e-9d0a-3b8c2a1f4e55';
		expect(isShareId(id)).toBe(true);
		expect(isShareId('Rechnung.pdf')).toBe(false);
		expect(isShareId(null)).toBe(false);
		expect(belongsTo(sharedKey(BASE, id, 2), BASE, id)).toBe(true);
		expect(belongsTo(sharedKey(BASE, id, 2), BASE, id.replace('0b', '1b'))).toBe(false);
		expect(shareOf(sharedKey(BASE, id, 2), BASE)).toBe(id);
		expect(shareOf(`${sharePath(BASE)}/${id}`, BASE)).toBeNull();
		expect(shareOf(`${BASE}/documents/${id}/2`, BASE)).toBeNull();
	});

	// Any website can post to the share target, also from a hidden frame, again and again (WX-01).
	it('keeps of a share only the files that fit the limits of the device', () => {
		const many = Array.from({ length: SHARED_MAX_FILES + 5 }, () => ({ size: 1 }));
		expect(fittingFiles(many)).toHaveLength(SHARED_MAX_FILES);
		const big = [{ size: SHARED_MAX_BYTES - 10 }, { size: 20 }, { size: 5 }];
		// One too large for what is left is skipped; a smaller one after it still fits (WR-04).
		expect(fittingFiles(big)).toEqual([big[0], big[2]]);
		const first = [{ size: SHARED_MAX_BYTES + 1 }, { size: 1 }, { size: 2 }];
		expect(fittingFiles(first)).toEqual([first[1], first[2]]);
	});

	it('names in the address of a share how many of its files were left out (WR-04)', () => {
		const id = '0b6f1c1e-6a8a-4a3e-9d0a-3b8c2a1f4e55';
		expect(shareAddress(BASE, id, 0)).toBe(`${sharePath(BASE)}?id=${id}`);
		expect(shareAddress(BASE, id, 3)).toBe(`${sharePath(BASE)}?id=${id}&left=3`);
		const left = (query: string) => leftOut(new URLSearchParams(query));
		expect(left(`id=${id}&left=3`)).toBe(3);
		for (const none of [`id=${id}`, 'left=0', 'left=-2', 'left=x', 'left=1e3', 'left=']) {
			expect(left(none), none).toBe(0);
		}
	});

	it('lets the shares past their hour go, then the oldest beyond the limits, never the newest', () => {
		const now = 10 * SHARED_FOR_MS;
		const share = (id: string, age: number, files: number, bytes = files) => ({
			id,
			kept: now - age,
			files,
			bytes
		});
		const within = [share('old', SHARED_FOR_MS + 1, 1), share('a', 3, 10), share('new', 0, 10)];
		expect(sharesToForget(within, 'new', now)).toEqual(['old']);
		const full = [share('a', 30, 20), share('b', 20, 20), share('c', 10, 10), share('new', 0, 10)];
		expect(sharesToForget(full, 'new', now)).toEqual(['a']);
		const heavy = [share('a', 20, 1, SHARED_MAX_BYTES), share('new', 0, 1, 10)];
		expect(sharesToForget(heavy, 'new', now)).toEqual(['a']);
		// The newest stays even past the limits on its own; it took only what fits.
		const alone = [share('new', 0, SHARED_MAX_FILES + 1)];
		expect(sharesToForget(alone, 'new', now)).toEqual([]);
	});

	it('groups the kept files into shares, skipping one removed while it looked (WR-03)', () => {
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
					: new Headers({ 'x-lekto-kept': String(kept), 'x-lekto-size': String(size) })
		});
		const entries = [
			entry(sharedKey(BASE, older, 0), now - 5),
			// Uploaded, and so removed, between listing the cache and reading this file.
			entry(sharedKey(BASE, older, 1), null),
			entry(sharedKey(BASE, older, 2), now - 5, 30),
			entry(sharedKey(BASE, newer, 0), now),
			entry(`${BASE}/elsewhere`, now)
		];
		const shares = groupShares(entries, BASE);
		expect(shares.get(older)).toEqual({
			share: { id: older, kept: now - 5, files: 2, bytes: 40 },
			requests: [sharedKey(BASE, older, 0), sharedKey(BASE, older, 2)]
		});
		expect(shares.get(newer)?.requests).toEqual([sharedKey(BASE, newer, 0)]);
		// The older share keeps its other files; an address of no share is one of its own.
		const forgotten = sharesToForget(
			[...shares.values()].map(({ share }) => share),
			newer,
			now
		);
		expect(forgotten).toEqual([]);
		const stray = groupShares(
			[{ ...entry(`${BASE}/elsewhere`, null), headers: new Headers() }],
			BASE
		);
		expect(
			sharesToForget(
				[...stray.values()].map(({ share }) => share),
				null,
				now
			)
		).toEqual([`${BASE}/elsewhere`]);
	});

	it('posts files to the share target, of the kinds an upload takes', () => {
		const target = manifest.share_target;
		expect(target.action).toBe(sharePath(BASE));
		expect([target.method, target.enctype]).toEqual(['POST', 'multipart/form-data']);
		const [files] = target.params.files;
		expect(files.name).toBe('files');
		for (const kind of files.accept) {
			const taken = kind.startsWith('.') ? skipReason(`file${kind}`, '') : skipReason('file', kind);
			expect(taken, kind).toBeNull();
		}
		for (const kind of ACCEPT.split(',')) expect(files.accept).toContain(kind);
	});
});
