// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-setup.md`.
import { configure } from '@testing-library/svelte';
import { afterAll, afterEach, beforeEach, vi } from 'vitest';
import { factKinds } from '#lib/fact-kinds.svelte.ts';
import { keepFocus } from '#lib/focus-keeper.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { runningTest, takeSlips, type Slip } from '#lib/testing/api.ts';
import { CATALOG } from '#lib/testing/fact-kinds.ts';
import { PATIENCE_MS } from '#lib/testing/time.ts';

// How long `waitFor` and `find*` wait for what a test expects, the same for every test.
configure({ asyncUtilTimeout: PATIENCE_MS });

// The kinds of facts, which the app loads with the user, are there from the start.
factKinds.set(CATALOG);
// So is the server's time zone, that of the tests' browser (`vite.config.ts`); a test of
// another browser stubs `TZ`.
serverDay.set('Europe/Berlin');

// The focus is kept as the app's layout keeps it (`routes/+layout.svelte`), in each test anew.
beforeEach(({ onTestFinished }) => {
	onTestFinished(keepFocus());
});

// No test leaves the next one a clock of its own or something stored; its spies and globals are
// given back by `vite.config.ts` (`restoreMocks`, `unstubGlobals`).
beforeEach(() => {
	vi.useRealTimers();
	localStorage.clear();
	sessionStorage.clear();
});

// Gives the pointer back after each test: a dialog or menu of bits-ui sets `pointer-events: none`
// on the body while it is open. No test switches the check of the pointer off
// (`pointerEventsCheck`).
afterEach(() => {
	document.body.style.pointerEvents = '';
});

// Frames on the real clock of the start, for each test that does not fake the clock; a test that
// fakes it (`fakeTime` in `lib/testing/time.ts`) gets fake frames.
const realTimeout = setTimeout;
const realClearTimeout = clearTimeout;
const frame = (callback: FrameRequestCallback): number =>
	Number(realTimeout(() => callback(performance.now()), 16));
const cancelFrame = (id: number): void => realClearTimeout(id);
window.requestAnimationFrame = frame;
window.cancelAnimationFrame = cancelFrame;
beforeEach(() => {
	if (vi.isFakeTimers()) return;
	window.requestAnimationFrame = frame;
	window.cancelAnimationFrame = cancelFrame;
});

// What fails a test beside its expectations: a request its fake API has no route for or an answer
// the API would not give (`lib/testing/api.ts`), and a warning of Svelte (a component bound to a
// plain object, one that changes what is not its own). Checked once the test finished, after every
// `afterEach`; what comes later fails the file at its end, by the name of the test it is from.
const slips: Slip[] = [];
const warn = console.warn;
console.warn = (...args: unknown[]) => {
	const said = String(args[0]).replaceAll('%c', '');
	if (said.startsWith('[svelte]')) slips.push({ test: runningTest(), what: said });
	warn(...args);
};
const late: Slip[] = [];
const taken = (): Slip[] => [...slips.splice(0), ...takeSlips()];
const words = (found: Slip[]): string => [...new Set(found.map(({ what }) => what))].join('\n');
beforeEach(({ onTestFinished }) => {
	late.push(...taken());
	const test = runningTest();
	onTestFinished(() => {
		const { own = [], others = [] } = Object.groupBy(taken(), (slip) =>
			slip.test === test ? 'own' : 'others'
		);
		late.push(...others);
		if (own.length > 0) throw new Error(words(own));
	});
});
afterAll(async () => {
	await new Promise((resolve) => realTimeout(resolve, 0));
	late.push(...taken());
	const byTest = Object.entries(Object.groupBy(late.splice(0), ({ test }) => test ?? 'no test'));
	if (byTest.length > 0)
		throw new Error(
			byTest.map(([test, found]) => `after the end of "${test}":\n${words(found!)}`).join('\n')
		);
});

// jsdom lacks a few browser APIs the components use.

if (!window.matchMedia) {
	window.matchMedia = (query: string) =>
		({
			matches: false,
			media: query,
			onchange: null,
			addListener: () => {},
			removeListener: () => {},
			addEventListener: () => {},
			removeEventListener: () => {},
			dispatchEvent: () => false
		}) as MediaQueryList;
}

if (!window.ResizeObserver) {
	window.ResizeObserver = class {
		observe() {}
		unobserve() {}
		disconnect() {}
	};
}

// Pointer capture, which the list of a `Select` (bits-ui) uses while it opens.
if (!Element.prototype.hasPointerCapture) {
	Element.prototype.hasPointerCapture = () => false;
	Element.prototype.setPointerCapture = () => {};
	Element.prototype.releasePointerCapture = () => {};
}

if (!Element.prototype.scrollIntoView) {
	Element.prototype.scrollIntoView = () => {};
}

// The place of a range of text (`CutText` measures its text by one): always an empty one.
if (!Range.prototype.getBoundingClientRect) {
	Range.prototype.getBoundingClientRect = () => new DOMRect();
}

// `execCommand`, which CodeMirror calls for the selection in a shadow root.
if (!document.execCommand) {
	document.execCommand = () => false;
}

// Component tests edit templates in a plain text area.
vi.mock('#lib/templates/codemirror.ts', () => import('#lib/testing/fake-template-editor.ts'));

// Component tests type a plain date input in place of the date picker.
vi.mock('#lib/components/DateInput.svelte', () => import('#lib/testing/FakeDateInput.svelte'));
