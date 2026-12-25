// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { configure } from '@testing-library/svelte';
import { afterEach, beforeEach, vi } from 'vitest';
import { factKinds } from '#lib/fact-kinds.svelte.ts';
import { keepFocus } from '#lib/focus-keeper.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { takeUnrouted, takeWrong } from '#lib/testing/api.ts';
import { CATALOG } from '#lib/testing/fact-kinds.ts';

// How long `waitFor` and `find*` wait for what a test expects, the same for every test.
configure({ asyncUtilTimeout: 10_000 });

// The kinds of facts, which the app loads with the user, are there from the start.
factKinds.set(CATALOG);
// So is the server's time zone, that of the tests' browser (`vite.config.ts`); a test of
// another browser stubs `TZ`.
serverDay.set('Europe/Berlin');

// The focus is kept as the app's layout keeps it (`routes/+layout.svelte`), in each test anew.
beforeEach(({ onTestFinished }) => {
	onTestFinished(keepFocus());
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

// A fake API answers only what a test routes, and as the API does (`lib/testing/api.ts`): a
// request it has no route for fails the test, and so does an answer the API would not give, both
// checked once the test finished, after every `afterEach`.
beforeEach(({ onTestFinished }) => {
	takeUnrouted();
	takeWrong();
	onTestFinished(() => {
		const missed = takeUnrouted();
		const wrong = [...new Set(takeWrong())];
		if (missed.length > 0)
			throw new Error(`requests without a route in the fake: ${missed.join(', ')}`);
		if (wrong.length > 0)
			throw new Error(`the fake answers what the API does not:\n${wrong.join('\n')}`);
	});
});

// A test fails when Svelte warns `binding_property_non_reactive`: a component bound to a plain
// object, not to `$state` (a rule's model without `$state`).
const unreactive: string[] = [];
const warn = console.warn;
console.warn = (...args: unknown[]) => {
	if (String(args[0]).includes('binding_property_non_reactive')) unreactive.push(String(args[0]));
	warn(...args);
};
beforeEach(({ onTestFinished }) => {
	unreactive.length = 0;
	onTestFinished(() => {
		const found = unreactive.splice(0);
		if (found.length > 0) throw new Error(`bound to a plain object: ${found[0]}`);
	});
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
