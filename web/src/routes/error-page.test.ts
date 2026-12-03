// The error page of the app: a start that failed.
import { render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRetries, RETRY_FIRST_MS } from '#lib/backoff.ts';
import { m } from '#lib/paraglide/messages.js';
import Page from './+error.svelte';

const state = vi.hoisted(() => ({ status: 500, error: null as App.Error | null }));
vi.mock('$app/state', () => ({
	page: {
		get status() {
			return state.status;
		},
		get error() {
			return state.error;
		}
	}
}));

const reload = vi.fn();

beforeEach(() => {
	forgetRetries();
	reload.mockReset();
	vi.useFakeTimers();
	vi.spyOn(Math, 'random').mockReturnValue(0.5);
	vi.stubGlobal('location', { ...window.location, reload });
});

afterEach(() => {
	vi.useRealTimers();
	vi.restoreAllMocks();
});

describe('the error page', () => {
	it('loads again by itself while the server cannot be reached, and says so', () => {
		state.status = 500;
		state.error = { status: 500, message: m.error_network(), unreachable: true };
		render(Page);
		expect(screen.getByText(m.error_network())).toBeTruthy();
		expect(screen.getByText(m.error_retrying())).toBeTruthy();
		vi.advanceTimersByTime(RETRY_FIRST_MS - 1);
		expect(reload).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(reload).toHaveBeenCalledOnce();
	});

	it('waits for the person after any other error, and on a page that does not exist', () => {
		state.status = 500;
		state.error = { status: 500, message: 'boom' };
		const { unmount } = render(Page);
		vi.advanceTimersByTime(10 * 60_000);
		unmount();
		state.status = 404;
		state.error = { status: 404, message: 'Not Found', unreachable: true };
		render(Page);
		vi.advanceTimersByTime(10 * 60_000);
		expect(reload).not.toHaveBeenCalled();
		expect(screen.queryByText(m.error_retrying())).toBeNull();
	});

	it('carries the marker the layout e2e finds it by, whatever its title (WR-12)', () => {
		// tests/e2e/layout.spec.ts counts a page that fell to this one by the marker, not by
		// titles copied from en.json that would no longer match once a text changes.
		for (const [status, title] of [
			[500, m.error_title()],
			[404, m.error_not_found()]
		] as const) {
			state.status = status;
			state.error = { status, message: 'Muster' };
			const { unmount } = render(Page);
			const marked = screen.getByTestId('error-page');
			expect(marked.querySelector('h1')?.textContent?.trim()).toBe(title);
			unmount();
		}
	});
});
