import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { gotoWithState } from '#lib/held-state.ts';
import { m } from '#lib/paraglide/messages.js';
import UnsavedGuard from './UnsavedGuard.svelte';

type Navigation = {
	type: string;
	delta?: number;
	from: { url: URL } | null;
	to: { url: URL } | null;
	cancel: () => void;
};

const kit = vi.hoisted(() => ({
	before: [] as ((navigation: Navigation) => void)[],
	after: [] as (() => void)[],
	goto: vi.fn(async () => {})
}));
vi.mock('$app/navigation', () => ({
	beforeNavigate: (guard: (navigation: Navigation) => void) => kit.before.push(guard),
	afterNavigate: (done: () => void) => kit.after.push(done),
	goto: kit.goto
}));

const HERE = new URL('http://lekto/ui/webhooks/hook/edit');
const LIST = new URL('http://lekto/ui/documents');
const INBOX = new URL('http://lekto/ui/inbox');

/** The person tries to leave; whether the guard held them back. */
function leave(to: URL, how: { type?: string; delta?: number } = {}): boolean {
	const cancel = vi.fn();
	kit.before.at(-1)?.({
		type: how.type ?? 'link',
		delta: how.delta,
		from: { url: HERE },
		to: { url: to },
		cancel
	});
	return cancel.mock.calls.length > 0;
}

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
		kit.before.length = 0;
		kit.after.length = 0;
		kit.goto.mockClear();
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
		await waitFor(() => expect(kit.goto).toHaveBeenCalledWith(LIST));
		expect(go).not.toHaveBeenCalled();
	});

	it('goes back in the history where the back button led: no new entry', async () => {
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(true);
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalledWith(-1));
		expect(kit.goto).not.toHaveBeenCalled();
	});

	it('lets the navigation it let go on through without asking again, then guards again', async () => {
		render(UnsavedGuard, { dirty: true });
		leave(LIST, { type: 'popstate', delta: -2 });
		await discard();
		await waitFor(() => expect(go).toHaveBeenCalledWith(-2));
		// The browser goes back now: the same guard sees it.
		expect(leave(LIST, { type: 'popstate', delta: -2 })).toBe(false);
		// Arrived (where the form stays, a pane of the same page): the next leaving asks again.
		kit.after.at(-1)?.();
		expect(leave(LIST)).toBe(true);
	});

	it('guards again when the navigation it let go on fails', async () => {
		kit.goto.mockRejectedValueOnce(new Error('the page could not load'));
		render(UnsavedGuard, { dirty: true });
		expect(leave(LIST)).toBe(true);
		await discard();
		await waitFor(() => expect(kit.goto).toHaveBeenCalledTimes(1));
		expect(leave(LIST)).toBe(true); // still on the form: asked again
	});

	it('carries on the state the held navigation had: the words of a search', async () => {
		render(UnsavedGuard, { dirty: true });
		const state = { words: 'Strom', by: 'u1' };
		// The header's search starts it; the guard holds it back.
		void gotoWithState(LIST, state);
		kit.goto.mockClear();
		expect(leave(LIST, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() => expect(kit.goto).toHaveBeenCalledWith(LIST, { state, persistState: true }));
	});

	it("carries U's wish to upload on with Verwerfen, and drops it where one stays", async () => {
		render(UnsavedGuard, { dirty: true });
		// U starts it; the guard holds it back, and the person stays.
		void gotoWithState(INBOX, { upload: true });
		kit.goto.mockClear();
		expect(leave(INBOX, { type: 'goto' })).toBe(true);
		await stay();
		expect(kit.goto).not.toHaveBeenCalled();
		// U again, and "Verwerfen": the inbox is reached with the wish.
		void gotoWithState(INBOX, { upload: true });
		kit.goto.mockClear();
		expect(leave(INBOX, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() =>
			expect(kit.goto).toHaveBeenCalledWith(INBOX, { state: { upload: true }, persistState: true })
		);
	});

	it.each<[string, URL, App.PageState]>([
		["U's wish to upload", INBOX, { upload: true }],
		['the words of a search', LIST, { words: 'Strom', by: 'u1' }]
	])('takes %s held back for no later link to the same address', async (_, to, state) => {
		render(UnsavedGuard, { dirty: true });
		void gotoWithState(to, state);
		expect(leave(to, { type: 'goto' })).toBe(true);
		await stay();
		kit.goto.mockClear();
		// Later a link to the same address, and "Verwerfen": it carries nothing.
		expect(leave(to)).toBe(true);
		await discard();
		await waitFor(() => expect(kit.goto).toHaveBeenCalledWith(to));
	});

	it('carries the wish once: a later link to the inbox it reached carries none', async () => {
		render(UnsavedGuard, { dirty: true });
		void gotoWithState(INBOX, { upload: true });
		expect(leave(INBOX, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() =>
			expect(kit.goto).toHaveBeenLastCalledWith(INBOX, {
				state: { upload: true },
				persistState: true
			})
		);
		kit.after.at(-1)?.(); // arrived
		kit.goto.mockClear();
		// Unsaved changes again, the link to the inbox and "Verwerfen": the inbox opens nothing.
		expect(leave(INBOX)).toBe(true);
		await discard();
		await waitFor(() => expect(kit.goto).toHaveBeenCalledWith(INBOX));
	});

	it('takes no state of a navigation to another address', async () => {
		render(UnsavedGuard, { dirty: true });
		void gotoWithState('http://lekto/ui/documents?tag=t1', { words: 'Strom' });
		kit.goto.mockClear();
		leave(LIST);
		await discard();
		await waitFor(() => expect(kit.goto).toHaveBeenCalledWith(LIST));
	});

	it('asks nothing of a move within the page that keeps the form', () => {
		render(UnsavedGuard, { dirty: true, keeps: () => true });
		expect(leave(new URL('http://lekto/ui/webhooks/hook/edit?pane=text'))).toBe(false);
	});

	it('keeps the state of a later navigation when an earlier one ends', async () => {
		render(UnsavedGuard, { dirty: true });
		let endFirst!: () => void;
		kit.goto
			.mockImplementationOnce(() => new Promise<void>((done) => (endFirst = done)))
			.mockImplementationOnce(() => new Promise<void>(() => {}));
		const first = gotoWithState(INBOX, { upload: true }); // under way
		void gotoWithState(LIST, { words: 'Strom', by: 'u1' }); // a second one starts
		endFirst();
		await first; // the first ends while the second is still under way
		kit.goto.mockClear();
		// The guard holds the second back now (SvelteKit asks it once the address is resolved).
		expect(leave(LIST, { type: 'goto' })).toBe(true);
		await discard();
		await waitFor(() =>
			expect(kit.goto).toHaveBeenCalledWith(LIST, {
				state: { words: 'Strom', by: 'u1' },
				persistState: true
			})
		);
	});
});
