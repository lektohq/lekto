import { waitFor } from '@testing-library/svelte';
import { flushSync } from 'svelte';
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { entryNumber, openPage, pressBack, arrived } from '#lib/testing/back.ts';
import { closesOnBack, entryShown, goInHistory } from './open-layers.svelte.ts';

/** What closed, in order. */
let closed: string[];
/** The entries SvelteKit's router heard the browser arrive at. */
let heard: (number | undefined)[];
/** The entry of the page shown; one page lies before it. */
let here: number;

beforeEach(() => {
	closed = [];
	heard = [];
	openPage();
	here = openPage();
	const router = () => heard.push(entryNumber());
	window.addEventListener('popstate', router);
	onTestFinished(() => window.removeEventListener('popstate', router));
});

/** Something opens over the page; it closes when asked, unless it `stays`. */
function open(name: string, { byEntry = false, stays = false } = {}) {
	const layer = $state({ open: true, byEntry });
	const end = $effect.root(() =>
		closesOnBack(
			() => layer.open,
			() => {
				closed.push(name);
				if (!stays) layer.open = false;
			},
			() => layer.byEntry
		)
	);
	flushSync();
	onTestFinished(end);
	return layer;
}

/** `happens` while the browser is on its way forward again after the next press. */
function meanwhile(happens: () => void) {
	const go = history.go.bind(history);
	vi.spyOn(history, 'go').mockImplementationOnce((delta) => {
		go(delta);
		expect(entryNumber()).toBe(here - 1);
		happens();
	});
}

describe('the back button of the browser', () => {
	it('closes the topmost, one with each press, and leaves the page once nothing is open', async () => {
		open('dialog');
		open('menu');
		await pressBack();
		expect(closed).toEqual(['menu']);
		await pressBack();
		expect(closed).toEqual(['menu', 'dialog']);
		expect(entryNumber()).toBe(here);
		expect(heard).toEqual([]);
		await pressBack();
		expect(heard).toEqual([here - 1]);
	});

	it('stays with what does not close: it asks first, or its action runs', async () => {
		open('dialog', { stays: true });
		await pressBack();
		await pressBack();
		expect(closed).toEqual(['dialog', 'dialog']);
		expect(entryNumber()).toBe(here);
		expect(heard).toEqual([]);
	});

	it('leaves the entry of what stands in one of its own, as long as it does', async () => {
		const beam = open('beam', { byEntry: true });
		await pressBack();
		expect([closed, heard]).toEqual([[], [here - 1]]);
		openPage();
		beam.byEntry = false;
		await pressBack();
		expect(closed).toEqual(['beam']);
	});

	it('holds up neither the forward button nor a jump over several entries', async () => {
		openPage();
		history.go(-1);
		await arrived();
		expect(heard).toEqual([here]);
		entryShown();
		open('dialog');
		history.forward();
		await arrived();
		expect(heard).toEqual([here, here + 1]);
		entryShown();
		history.go(-2);
		await arrived();
		expect(heard).toEqual([here, here + 1, here - 1]);
		expect(closed).toEqual([]);
	});

	it('lets the app go its own step over what is open, that one alone', async () => {
		open('question', { stays: true });
		goInHistory(-1);
		await arrived();
		expect([closed, heard]).toEqual([[], [here - 1]]);
		openPage();
		await pressBack();
		expect(closed).toEqual(['question']);
		expect(heard).toEqual([here - 1]);
	});

	it.each([
		['leads one further back', () => history.back(), 2],
		['is dropped', () => {}, 1]
	])('finds back to the page where the step forward %s', async (_, instead, away) => {
		here = openPage();
		open('dialog');
		open('menu');
		// As the browser does when Back is pressed again at the same moment.
		vi.spyOn(history, 'go').mockImplementationOnce(instead);
		await pressBack();
		expect(entryNumber()).toBe(here - away);
		await waitFor(() => expect(entryNumber()).toBe(here));
		expect(closed).toEqual(['menu']);
		expect(heard).toEqual([]);
	});

	it('counts from the entry shown, also after a link to a part of the page', async () => {
		// SvelteKit numbers the entry the browser made for such a link once the browser tells it.
		window.addEventListener(
			'hashchange',
			() => history.replaceState({ 'sveltekit:metadata': { historyIndex: here + 1 } }, '', '#main'),
			{ once: true }
		);
		location.hash = '#main';
		await arrived();
		expect(entryNumber()).toBe(here + 1);
		heard = [];
		open('dialog');
		await pressBack();
		expect(closed).toEqual(['dialog']);
		expect(entryNumber()).toBe(here + 1);
		expect(heard).toEqual([]);
	});

	it('closes nothing else where the topmost closed by itself meanwhile', async () => {
		open('dialog');
		const menu = open('menu');
		meanwhile(() => {
			menu.open = false;
			flushSync();
		});
		await pressBack();
		expect(closed).toEqual([]);
		expect(entryNumber()).toBe(here);
	});

	it('closes it also where the state of the page changed before the browser was back', async () => {
		open('dialog');
		meanwhile(entryShown);
		await pressBack();
		expect(closed).toEqual(['dialog']);
		expect(entryNumber()).toBe(here);
		expect(heard).toEqual([]);
	});

	it('goes on from a page that opened before the browser was back at the one shown', async () => {
		open('dialog', { stays: true });
		meanwhile(() => {
			history.pushState({ 'sveltekit:metadata': { historyIndex: here + 1 } }, '', '/ui/next');
			entryShown();
		});
		await pressBack();
		expect(closed).toEqual([]);
		expect(entryNumber()).toBe(here + 1);
		const next = openPage();
		await pressBack();
		expect(closed).toEqual(['dialog']);
		expect(entryNumber()).toBe(next);
	});
});

describe("the system's own request to close, where the browser hands it on", () => {
	/** The part of `CloseWatcher` the app uses, as the browser has it. */
	class FakeWatcher {
		static alive: FakeWatcher[] = [];
		oncancel: ((event: Event) => void) | null = null;
		onclose: (() => void) | null = null;
		constructor() {
			FakeWatcher.alive.push(this);
		}
		destroy() {
			FakeWatcher.alive = FakeWatcher.alive.filter((each) => each !== this);
		}
		/** The system asks; only a person who did something on the page since lets it be held back. */
		static ask(cancelable: boolean) {
			const topmost = FakeWatcher.alive.at(-1)!;
			const cancel = new Event('cancel', { cancelable });
			topmost.oncancel?.(cancel);
			if (!cancel.defaultPrevented) {
				topmost.destroy();
				topmost.onclose?.();
			}
			flushSync();
		}
	}

	beforeEach(() => {
		FakeWatcher.alive = [];
		vi.stubGlobal('CloseWatcher', FakeWatcher);
	});

	it.each([
		['held back', true],
		['not to be held back', false]
	])('closes the topmost alone, the request %s', (_, cancelable) => {
		open('dialog');
		open('menu');
		FakeWatcher.ask(cancelable);
		expect(closed).toEqual(['menu']);
		FakeWatcher.ask(cancelable);
		expect(closed).toEqual(['menu', 'dialog']);
		expect(FakeWatcher.alive).toEqual([]);
	});

	it('reaches what stays each time anew', () => {
		open('dialog', { stays: true });
		for (const cancelable of [true, false, false, true]) FakeWatcher.ask(cancelable);
		expect(closed).toEqual(['dialog', 'dialog', 'dialog', 'dialog']);
		expect(FakeWatcher.alive).toHaveLength(1);
	});

	it('reaches what stands in an entry of its own too', () => {
		open('beam', { byEntry: true });
		FakeWatcher.ask(true);
		expect(closed).toEqual(['beam']);
	});
});
