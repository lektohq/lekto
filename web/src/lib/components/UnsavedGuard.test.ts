import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { goto as navigateTo } from '$app/navigation';
import { gotoWithState } from '#lib/held-state.ts';
import { m } from '#lib/paraglide/messages.js';
import { arrive, follow, HERE, leave } from '#lib/testing/leaving.ts';
import { unsaved } from '#lib/unsaved.svelte.ts';
import UnsavedGuard from './UnsavedGuard.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/leaving.ts'));

const LIST = new URL('http://lekto/ui/documents');
const INBOX = new URL('http://lekto/ui/inbox');
const goto = vi.mocked(navigateTo);

async function discard() {
	const question = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
	await userEvent.click(within(question).getByRole('button', { name: m.unsaved_discard() }));
}

/** The person stays: "Abbrechen". */
async function stay() {
	const question = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
	await userEvent.click(within(question).getByRole('button', { name: m.cancel() }));
	await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
}

describe('UnsavedGuard', () => {
	let go: ReturnType<typeof vi.spyOn>;

	beforeEach(() => {
		goto.mockClear();
		go = vi.spyOn(history, 'go').mockImplementation(() => {});
	});

	afterEach(() => vi.restoreAllMocks());

	it('lets the person go while nothing changed', () => {
		render(UnsavedGuard, { dirty: false });
		expect(leave(LIST)).toBe(false);
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('asks before a link leaves, and goes there on "Verwerfen"', async () => {
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST)).toBe(true);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(LIST));
		expect(go).not.toHaveBeenCalled();
	});

	it('goes back in the history where the back button led: no new entry', async () => {
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(true);
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalledWith(-1));
		expect(goto).not.toHaveBeenCalled();
	});

	it('lets the navigation it let go on through without asking again, then guards again', async () => {
		render(UnsavedGuard, { dirty: true });
		leave(LIST, { type: 'popstate', delta: -2 });
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalledWith(-2));
		// The browser goes back now: the same guard sees it.
		expect(leave(LIST, { type: 'popstate', delta: -2 })).toBe(false);
		// Arrived (where the form stays, a pane of the same page): the next leaving asks again.
		arrive();
		expect(leave(LIST)).toBe(true);
	});

	it('guards again when the navigation it let go on fails', async () => {
		goto.mockRejectedValueOnce(new Error('the page could not load'));
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST)).toBe(true);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledTimes(1));
		expect(leave(LIST)).toBe(true); // still on the form: asked again
	});

	it('carries on the state the held navigation had: the words of a search', async () => {
		render(UnsavedGuard, { dirty: true });
		const state = { words: 'Strom' };
		// The header's search starts it; the guard holds it back.
		void gotoWithState(LIST, state);
		goto.mockClear();
		expect(leave(LIST, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(LIST, { state, persistState: true }));
	});

	it("carries U's wish to upload on with Verwerfen, and drops it where one stays", async () => {
		render(UnsavedGuard, { dirty: true });
		// U starts it; the guard holds it back, and the person stays.
		void gotoWithState(INBOX, { upload: true });
		goto.mockClear();
		expect(leave(INBOX, { type: 'goto' })).toBe(true);
		await stay();
		expect(goto).not.toHaveBeenCalled();
		// U again, and "Verwerfen": the inbox is reached with the wish.
		void gotoWithState(INBOX, { upload: true });
		goto.mockClear();
		expect(leave(INBOX, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith(INBOX, { state: { upload: true }, persistState: true })
		);
	});

	it.each<[string, URL, App.PageState]>([
		["U's wish to upload", INBOX, { upload: true }],
		['the words of a search', LIST, { words: 'Strom' }]
	])('takes %s held back for no later link to the same address', async (_, to, state) => {
		render(UnsavedGuard, { dirty: true });
		void gotoWithState(to, state);
		expect(leave(to, { type: 'goto' })).toBe(true);
		await stay();
		goto.mockClear();
		// Later a link to the same address, and "Verwerfen": it carries nothing.
		expect(leave(to)).toBe(true);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(to));
	});

	it('carries the wish once: a later link to the inbox it reached carries none', async () => {
		render(UnsavedGuard, { dirty: true });
		void gotoWithState(INBOX, { upload: true });
		expect(leave(INBOX, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() =>
			expect(goto).toHaveBeenLastCalledWith(INBOX, {
				state: { upload: true },
				persistState: true
			})
		);
		arrive(); // arrived
		goto.mockClear();
		// Unsaved changes again, the link to the inbox and "Verwerfen": the inbox opens nothing.
		expect(leave(INBOX)).toBe(true);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(INBOX));
	});

	it('takes no state of a navigation to another address', async () => {
		render(UnsavedGuard, { dirty: true });
		void gotoWithState('http://lekto/ui/documents?tag=t1', { words: 'Strom' });
		goto.mockClear();
		leave(LIST);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(LIST));
	});

	it('lets the link go on that drops the changes, and no other to its address', () => {
		render(UnsavedGuard, { dirty: true });
		const [cancel, other] = [document.createElement('a'), document.createElement('a')];
		cancel.dataset.discards = '';
		for (const link of [cancel, other]) {
			link.href = LIST.pathname;
			document.body.append(link);
			onTestFinished(() => link.remove());
		}
		expect(follow(cancel)).toBe(false);
		expect(follow(other)).toBe(true);
	});

	it('asks nothing of a move within the page that keeps the form', () => {
		render(UnsavedGuard, { dirty: true, keeps: () => true });
		expect(leave(new URL('http://lekto/ui/webhooks/hook/edit?pane=text'))).toBe(false);
	});

	it('keeps the state of a later navigation when an earlier one ends', async () => {
		render(UnsavedGuard, { dirty: true });
		let endFirst!: () => void;
		goto
			.mockImplementationOnce(() => new Promise<void>((done) => (endFirst = done)))
			.mockImplementationOnce(() => new Promise<void>(() => {}));
		const first = gotoWithState(INBOX, { upload: true }); // under way
		void gotoWithState(LIST, { words: 'Strom' }); // a second one starts
		endFirst();
		await first; // the first ends while the second is still under way
		goto.mockClear();
		// The guard holds the second back now (SvelteKit asks it once the address is resolved).
		expect(leave(LIST, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith(LIST, {
				state: { words: 'Strom' },
				persistState: true
			})
		);
	});

	it('asks nothing as something opens over the page: the Beam', () => {
		render(UnsavedGuard, { dirty: true });
		expect(leave(HERE, { type: 'goto', shallow: true })).toBe(false);
	});

	it('asks where the back button leaves for a page with something open over it', async () => {
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST, { type: 'popstate', delta: -1, shallow: true })).toBe(true);
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalledWith(-1));
	});

	it("leaves closing the window to the browser's own question", () => {
		render(UnsavedGuard, { dirty: true });
		expect(leave(null, { type: 'leave' })).toBe(true);
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('asks once where two hold something unsaved, and "Verwerfen" counts for both', async () => {
		render(UnsavedGuard, { dirty: true });
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(true);
		expect(await screen.findAllByRole('alertdialog')).toHaveLength(1);
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalledTimes(1));
		await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
		expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(false);
		// Arrived: both guard again.
		arrive();
		expect(leave(LIST)).toBe(true);
	});

	it('guards the next form once the one it let go is gone', async () => {
		const left = render(UnsavedGuard, { dirty: true });
		leave(LIST, { type: 'popstate', delta: -1 });
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalled());
		// Its page is gone before anything there hears of the arrival.
		left.unmount();
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST)).toBe(true);
	});

	it('asks for the next form where the one that asked is gone', async () => {
		const left = render(UnsavedGuard, { dirty: true });
		leave(LIST);
		await screen.findByRole('alertdialog');
		left.unmount();
		render(UnsavedGuard, { dirty: true });
		expect(leave(INBOX)).toBe(true);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(INBOX));
	});
});

describe('what ends a form without a navigation to hold back: signing out, a new version', () => {
	beforeEach(() => void goto.mockClear());

	it('goes on at once with nothing unsaved', async () => {
		render(UnsavedGuard, { dirty: false });
		const going = vi.fn(async () => {});
		expect(await unsaved.before(going)).toBe(true);
		expect(going).toHaveBeenCalledTimes(1);
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('asks first over what is unsaved, and does nothing where the person stays', async () => {
		render(UnsavedGuard, { dirty: true });
		const going = vi.fn(async () => {});
		const went = unsaved.before(going);
		await stay();
		expect(await went).toBe(false);
		expect(going).not.toHaveBeenCalled();
		expect(leave(LIST)).toBe(true); // still guarded
	});

	it('asks no second time on the way it leads to, and again where that failed', async () => {
		render(UnsavedGuard, { dirty: true });
		let end!: () => void;
		const going = vi.fn(() => new Promise<void>((done) => (end = done)));
		const went = unsaved.before(going);
		await discard();
		await waitFor(() => expect(going).toHaveBeenCalledTimes(1));
		arrive(); // another navigation arrives meanwhile
		expect(leave(LIST, { type: 'goto' })).toBe(false);
		end();
		expect(await went).toBe(true);
		expect(leave(LIST)).toBe(true); // the form is still there
	});

	it('hands what went wrong to the one that asked', async () => {
		render(UnsavedGuard, { dirty: true });
		const went = unsaved.before(() => Promise.reject(new Error('refused')));
		const refused = expect(went).rejects.toThrow('refused');
		await discard();
		await refused;
		expect(leave(LIST)).toBe(true);
	});

	it('tells the one that asked first that the person stays where another asks next', async () => {
		render(UnsavedGuard, { dirty: true });
		const first = unsaved.before(vi.fn());
		const next = vi.fn(async () => {});
		const second = unsaved.before(next);
		expect(await first).toBe(false);
		await discard();
		expect(await second).toBe(true);
		expect(next).toHaveBeenCalledTimes(1);
	});

	it('leaves the page of a session that is over without asking', async () => {
		render(UnsavedGuard, { dirty: true });
		let held: boolean | undefined;
		await unsaved.pass(async () => void (held = leave(LIST, { type: 'goto' })));
		expect(held).toBe(false);
		// The page loads anew: the browser is not asked to hold it either.
		await unsaved.pass(() => {});
		expect(leave(null, { type: 'leave' })).toBe(false);
	});
});

describe('UnsavedGuard of a dialog', () => {
	const TAB = new URL('http://lekto/ui/webhooks/hook/edit?tab=runs');
	const dialog = (dirty: boolean) => {
		const onclose = vi.fn();
		const { component } = render(UnsavedGuard, { dirty, onclose });
		return { onclose, close: () => component.close() };
	};

	beforeEach(() => void goto.mockClear());

	it('closes at once with nothing unsaved, and asks over what is', async () => {
		const clean = dialog(false);
		clean.close();
		expect(clean.onclose).toHaveBeenCalledExactlyOnceWith(false);

		const { onclose, close } = dialog(true);
		close();
		await stay();
		expect(onclose).not.toHaveBeenCalled();
		close();
		await discard();
		await waitFor(() => expect(onclose).toHaveBeenCalledTimes(1));
		expect(goto).not.toHaveBeenCalled();
	});

	it('closes as the page is left, held back only over what is unsaved', async () => {
		const clean = dialog(false);
		expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(false);
		expect(clean.onclose).toHaveBeenCalledExactlyOnceWith(true);

		const { onclose } = dialog(true);
		expect(leave(LIST)).toBe(true);
		expect(onclose).not.toHaveBeenCalled();
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(LIST));
	});

	it.each([
		['the back button', { type: 'popstate', delta: -1 }],
		['a link', { type: 'link' }]
	])('asks and closes too where %s leads to another tab of the page', (_, how) => {
		dialog(true);
		expect(leave(TAB, how)).toBe(true);
		cleanup();
		const { onclose } = dialog(false);
		leave(TAB, how);
		expect(onclose).toHaveBeenCalled();
	});

	it.each([
		['the app changes the address of the page', TAB, { type: 'goto' }],
		['the Beam opens over it', HERE, { type: 'goto', shallow: true }]
	])('stays, unasked, where %s', (_, to, how) => {
		const { onclose } = dialog(true);
		expect(leave(to, how)).toBe(false);
		expect(onclose).not.toHaveBeenCalled();
	});

	it('keeps the question that stands where the form around it is asked next', async () => {
		const { close } = dialog(true);
		render(UnsavedGuard, { dirty: true });
		close(); // Escape in the dialog of the form
		const asked = await screen.findByRole('alertdialog');
		expect(leave(LIST)).toBe(true);
		await tick();
		expect(screen.getAllByRole('alertdialog')).toEqual([asked]);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(LIST));
	});

	it('goes the later way where the question stands already', async () => {
		const { onclose, close } = dialog(true);
		close(); // Escape
		await screen.findByRole('alertdialog');
		expect(leave(LIST)).toBe(true); // and then the back button
		expect(screen.getAllByRole('alertdialog')).toHaveLength(1);
		await discard();
		await waitFor(() => expect(goto).toHaveBeenCalledWith(LIST));
		expect(onclose).not.toHaveBeenCalled(); // leaving closes it
	});
});
