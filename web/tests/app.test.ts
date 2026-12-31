// The installed app (web/DESIGN.md, "App"): the manifest, its icons, the colour of the bars from
// the tokens, the safe areas, and what the service worker says to the app. What the worker keeps
// is held beside its module (`lib/app-cache.test.ts`).
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { modeStorageKey } from 'mode-watcher';
import { describe, expect, it, onTestFinished } from 'vitest';
import de from '../messages/de.json';
import en from '../messages/en.json';
import css from '../src/app.css?raw';
import html from '../src/app.html?raw';
import themeScript from '../static/theme.js?raw';
import workerSource from '../src/service-worker/index.ts?raw';
import manifestText from '../static/manifest.webmanifest?raw';
import { PAGES } from '#lib/addresses.ts';
import { sharePath } from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import { ACCEPT, skipReason } from '#lib/intake.ts';
import { setThemeColor, THEME_COLORS } from '#lib/theme-color.ts';
import { classesOf, classRule, components, elementsOf, sets, tagOf } from './sources.ts';

const icons = import.meta.glob<string>('/static/*.{png,svg}', {
	query: '?inline',
	import: 'default',
	eager: true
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

describe('the manifest', () => {
	const manifest = JSON.parse(manifestText) as {
		id: string;
		start_url: string;
		scope: string;
		display: string;
		background_color: string;
		theme_color: string;
		icons: { src: string; sizes: string; type: string; purpose: string }[];
		lang: string;
		description: string;
		description_localized: { de: string };
		shortcuts: { name: string; name_localized: { de: string }; url: string }[];
	};

	it('starts the app below the base and keeps the sign-in by a provider in it', () => {
		expect(manifest.id).toBe(`${BASE}/`);
		expect(manifest.start_url).toBe(`${BASE}/`);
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
			expect(icons[file], file).toBeDefined();
			expect(icons[file].startsWith(`data:${icon.type}`), file).toBe(true);
			if (icon.type === 'image/png') {
				const [width, height] = icon.sizes.split('x').map(Number);
				expect(pngSize(icons[file])).toEqual([width, height]);
			}
		}
		expect(manifest.icons.some((icon) => icon.purpose === 'maskable')).toBe(true);
		expect(manifest.icons.some((icon) => icon.sizes === '512x512' && icon.purpose === 'any')).toBe(
			true
		);
	});

	it('says in both languages what the app is and where its shortcuts lead', () => {
		expect(manifest.lang).toBe('en');
		expect(manifest.description).toBeTruthy();
		expect(manifest.description_localized.de).toBeTruthy();
		expect(
			manifest.shortcuts.map(({ name, name_localized, url }) => [name, name_localized.de, url])
		).toEqual([
			[en.nav_inbox, de.nav_inbox, PAGES.inbox],
			[en.nav_documents, de.nav_documents, PAGES.documents]
		]);
	});

	it('is linked from the page with the colour of the bars', () => {
		expect(html).toContain('rel="manifest" href="%sveltekit.assets%/manifest.webmanifest"');
		expect(html).toContain(`<meta name="theme-color" content="${THEME_COLORS.light}" />`);
	});
});

/** `theme.js` run in a window with this storage, as the browser has it, on a system that is dark
 * or not: the window, and the page as the script leaves it. */
function start(storage: PropertyDescriptor, dark = false): { window: Window; page: Document } {
	const matchMedia = (query: string) => ({
		matches: query === '(prefers-color-scheme: dark)' && dark
	});
	const window = { matchMedia } as unknown as Window;
	Object.defineProperty(window, 'localStorage', { ...storage, configurable: true });
	const page = new DOMParser().parseFromString(html, 'text/html');
	new Function('window', 'document', themeScript)(window, page);
	return { window, page };
}

describe('the colour of the bars', () => {
	it("is the header's ground, light and dark", () => {
		expect([THEME_COLORS.light, THEME_COLORS.dark]).toEqual(token('card'));
	});

	it('follows the app from light to dark and back', () => {
		const bars = document.createElement('meta');
		bars.name = 'theme-color';
		document.head.append(bars);
		onTestFinished(() => bars.remove());
		const [light, dark] = token('card');
		setThemeColor(true);
		expect(bars.content).toBe(dark);
		setThemeColor(false);
		expect(bars.content).toBe(light);
	});
});

describe('light or dark before the first paint', () => {
	it.each([
		{ chosen: 'dark', system: false, shown: 'dark' as const },
		{ chosen: 'dark', system: true, shown: 'dark' as const },
		{ chosen: 'light', system: false, shown: 'light' as const },
		{ chosen: 'light', system: true, shown: 'light' as const },
		{ chosen: 'system', system: false, shown: 'light' as const },
		{ chosen: 'system', system: true, shown: 'dark' as const },
		{ chosen: null, system: false, shown: 'light' as const },
		{ chosen: null, system: true, shown: 'dark' as const }
	])('is $shown: chosen $chosen, a dark system $system', ({ chosen, system, shown }) => {
		const getItem = (key: string) => (key === modeStorageKey.current ? chosen : null);
		const { page } = start({ value: { getItem } }, system);
		expect({
			dark: page.documentElement.classList.contains('dark'),
			scheme: page.documentElement.style.colorScheme,
			bars: page.querySelector('meta[name="theme-color"]')?.getAttribute('content')
		}).toEqual({ dark: shown === 'dark', scheme: shown, bars: THEME_COLORS[shown] });
	});

	it('is decided by a script the page loads after its head', () => {
		expect(html).toMatch(/<script src="%sveltekit\.assets%\/theme\.js"><\/script>\s*<\/head>/);
	});
});

describe('the start without browser storage', () => {
	const BLOCKED = {
		get() {
			throw new DOMException('The operation is insecure.', 'SecurityError');
		}
	};

	it.each([
		['blocked site data', BLOCKED],
		['no DOM storage', { value: null }]
	])('finds one in memory with %s', (_, storage) => {
		const { localStorage } = start(storage).window;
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
		expect(start({ value: own }).window.localStorage).toBe(own);
	});
});

describe('the safe areas of the installed app', () => {
	it('reaches under the notch and the home indicator', () => {
		expect(html).toContain('viewport-fit=cover');
	});

	it('shrinks with the keyboard of Android rather than standing under it', () => {
		expect(html).toContain('interactive-widget=resizes-content');
	});

	// A surface that covers the whole phone screen or stands at its bottom edge keeps the insets
	// free: full-screen editors, bars stuck to the bottom, sheets from below, fixed buttons, and
	// a sheet from the right (the Beam, the template editor).
	const edge = classRule(
		({ core, variants }, beside) =>
			(core === 'h-dvh' && variants.length === 0) ||
			(/^bottom-/.test(core) && (sets(beside, 'sticky') || sets(beside, 'fixed'))) ||
			(core === 'inset-x-0' && variants.includes('data-[side=bottom]')) ||
			(core === 'w-full' && variants.includes('data-[side=right]'))
	);

	const atEdge = Object.entries(components).filter(([path, source]) => edge(source, path));

	it('finds the surfaces at the edge at all: an each over none would test nothing', () => {
		expect(atEdge.length).toBeGreaterThan(5);
	});

	it.each(atEdge)('%s keeps the safe area free', (_, source) => {
		expect(source).toContain('env(safe-area-inset-');
	});
});

describe('the safe areas beside the notch, a phone held sideways', () => {
	const sheet = components['/src/lib/components/ui/sheet/sheet-content.svelte'];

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
		const plain = (source: string) =>
			elementsOf(source, 'Sheet.Content')
				.filter((node) => /\sside="right"/.test(tagOf(node, source)))
				.flatMap((node) => classesOf(node, source))
				.some(
					({ core, variants }) =>
						/^p[xr]?-(?!0$)/.test(core) && !variants.includes('data-[side=right]')
				);
		expect(plain('<Sheet.Content side="right" class="gap-0 sm:pr-4">x</Sheet.Content>')).toBe(true);
		expect(
			Object.entries(components)
				.filter(([, source]) => plain(source))
				.map(([path]) => path)
		).toEqual(['/src/lib/components/AppShell.svelte']);
		// The menu's sheet pads all round (`p-4`) and says its right side by the side.
		expect(components['/src/lib/components/AppShell.svelte']).toContain(
			'data-[side=right]:pr-[max(1rem,env(safe-area-inset-right))]'
		);
	});

	it('keeps the way to the top and the toasts clear of the right edge', () => {
		expect(components['/src/lib/components/ToTop.svelte']).toContain(
			'right-[max(1.75rem,calc(env(safe-area-inset-right)+0.75rem))]'
		);
		const layout = components['/src/routes/+layout.svelte'];
		expect(layout).toMatch(/\boffset=\{\{[^}]*env\(safe-area-inset-right\)[^}]*\}\}/);
		expect(layout).toMatch(/\bmobileOffset=\{\{[^}]*env\(safe-area-inset-right\)[^}]*\}\}/);
	});
});

describe('where the toasts stand (DESIGN.md, "Alerts")', () => {
	const layout = components['/src/routes/+layout.svelte'];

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
		expect(components['/src/lib/components/AppShell.svelte']).toMatch(
			/<header class="sticky top-0 z-40 border-b bg-card">\s*(?:<!--[\s\S]*?-->\s*)?<div class="flex h-16\b/
		);
	});

	it('leaves out the toast where what was made stands where the person acted', () => {
		// A contact, type or tag made for a picker stands in the picker (`MasterDataCreate`).
		expect(components['/src/lib/components/MasterDataCreate.svelte']).not.toMatch(
			/toast\.success\(/
		);
	});
});

describe('the number on the app’s icon', () => {
	it('is the caller’s own inbox, and the stale notification goes with it', () => {
		const layout = components['/src/routes/(app)/+layout.svelte'];
		expect(layout).toContain('setAppBadge(inbox.own)');
		expect(layout).not.toMatch(/setAppBadge\(inbox\.summary/);
		expect(layout).toMatch(/inbox\.own === 0\) void closeWaiting\(\)/);
	});
});

describe('a tap on a notification', () => {
	it('asks the open app to go there before any address is loaded', () => {
		// `navigate()` only for a window that did not answer.
		const asks = workerSource.indexOf('await askToOpen(app, url)');
		const loads = workerSource.indexOf('app.navigate(url)');
		expect(asks).toBeGreaterThan(-1);
		expect(loads).toBeGreaterThan(asks);
		expect(workerSource.match(/\.navigate\(/g)).toHaveLength(1);
	});

	it('is heard by the app from its start', () => {
		expect(components['/src/routes/+layout.svelte']).toMatch(/answerOpen\(BASE, /);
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
