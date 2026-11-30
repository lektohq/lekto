/**
 * Dialogs, menus and lists close as bits-ui closes them: it leaves them on the page until their
 * exit animations end, and since 2.20 it looks for those a frame later even where the browser
 * has none (jsdom). A test that goes on right after closing one waits until it left.
 */
import { screen, waitFor, type ByRoleMatcher } from '@testing-library/svelte';
import { expect } from 'vitest';

/** Wait until no element of `role` (named `name`) is on the page any more, hidden or not; or,
 * given an element, until it left (where another test may have left one of its kind). */
export async function left(
	role: ByRoleMatcher | HTMLElement,
	name?: string | RegExp
): Promise<void> {
	if (role instanceof HTMLElement) {
		await waitFor(() => expect(role.isConnected).toBe(false));
		return;
	}
	await waitFor(() => expect(screen.queryByRole(role, { name, hidden: true })).toBeNull());
}
