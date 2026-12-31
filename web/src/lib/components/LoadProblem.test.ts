import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRetries, RETRY_FIRST_MS } from '#lib/backoff.ts';
import { m } from '#lib/paraglide/messages.js';
import LoadProblem from './LoadProblem.svelte';
import UnsavedGuard from './UnsavedGuard.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

beforeEach(() => {
	forgetRetries();
	vi.useFakeTimers();
	vi.spyOn(Math, 'random').mockReturnValue(0.5);
});

describe('LoadProblem', () => {
	it('says what went wrong and offers to try again', () => {
		const onretry = vi.fn();
		render(LoadProblem, { problem: 'boom', onretry });
		expect(screen.getByRole('alert').textContent).toContain('boom');
		expect(screen.getByRole('button', { name: m.retry() })).toBeTruthy();
		// Any other problem waits for the person.
		vi.advanceTimersByTime(10 * 60_000);
		expect(onretry).not.toHaveBeenCalled();
		expect(screen.queryByText(m.error_retrying())).toBeNull();
	});

	it('tries again by itself while the server cannot be reached, each time later', () => {
		// Lekto restarts after an update: it tries again by itself.
		const onretry = vi.fn();
		const { unmount } = render(LoadProblem, { problem: m.error_network(), onretry });
		expect(screen.getByText(m.error_retrying())).toBeTruthy();
		vi.advanceTimersByTime(RETRY_FIRST_MS - 1);
		expect(onretry).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(onretry).toHaveBeenCalledTimes(1);
		// Still not there: the second wait is twice the first.
		vi.advanceTimersByTime(2 * RETRY_FIRST_MS - 1);
		expect(onretry).toHaveBeenCalledTimes(1);
		vi.advanceTimersByTime(1);
		expect(onretry).toHaveBeenCalledTimes(2);
		// Loaded, the problem goes: nothing asks any more.
		unmount();
		vi.advanceTimersByTime(10 * 60_000);
		expect(onretry).toHaveBeenCalledTimes(2);
	});

	it('says that there is no connection, and tries again by itself once it is back', async () => {
		const onretry = vi.fn();
		const connected = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
		render(LoadProblem, { problem: 'boom', onretry });
		expect(screen.getByRole('alert').textContent).toContain(m.offline_problem());
		expect(onretry).not.toHaveBeenCalled();
		connected.mockReturnValue(true);
		window.dispatchEvent(new Event('online'));
		await tick();
		expect(onretry).toHaveBeenCalledOnce();
	});

	// An update took a file of the app away, or a proxy asks to sign in again.
	it.each([
		['a file of the app is gone', () => m.part_gone()],
		['the answer is not Lekto’s', () => m.answer_not_lekto()]
	])('offers to load the app anew where %s, asking before', async (_, problem) => {
		vi.useRealTimers();
		const reload = vi.fn();
		vi.stubGlobal('location', { ...window.location, reload });
		render(UnsavedGuard, { dirty: true });
		render(LoadProblem, { problem: problem(), onretry: vi.fn() });
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		const again = screen.getByRole('button', { name: m.app_update_reload() });
		await fireEvent.click(again);
		const question = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		expect(reload).not.toHaveBeenCalled();
		await fireEvent.click(within(question).getByRole('button', { name: m.unsaved_discard() }));
		await waitFor(() => expect(reload).toHaveBeenCalledOnce());
	});

	it('does not try by itself what it cannot try at all', () => {
		render(LoadProblem, { problem: m.error_network() });
		expect(screen.queryByText(m.error_retrying())).toBeNull();
	});
});
