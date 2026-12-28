/**
 * Dialogs, menus and lists close as bits-ui closes them: they stay on the page until their exit
 * animations end, at least a frame. A test that goes on right after closing one waits until it
 * left. A menu opens as the pointer goes down.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
 */
import { fireEvent, screen, waitFor, within, type ByRoleMatcher } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { expect } from 'vitest';

/** Every layer that was closed and is still on its way out. */
const LEAVING = ['dialog', 'alertdialog', 'menu', 'listbox']
	.map((role) => `[role="${role}"][data-state="closed"]`)
	.join();

/** Wait until no element of `role` (named `name`) is on the page any more, hidden or not; or,
 * given an element, until it left (where another test may have left one of its kind). What was
 * closed with it, such as the question above a dialog, has left then too. */
export async function left(
	role: ByRoleMatcher | HTMLElement,
	name?: string | RegExp
): Promise<void> {
	await waitFor(() => {
		if (role instanceof HTMLElement) expect(role.isConnected).toBe(false);
		else expect(screen.queryByRole(role, { name, hidden: true })).toBeNull();
		expect(document.querySelector(LEAVING)).toBeNull();
	});
}

/** Open the menu of `trigger`, and give it. */
export async function openMenu(trigger: HTMLElement): Promise<HTMLElement> {
	await fireEvent.pointerDown(trigger, { button: 0, pointerType: 'mouse' });
	return screen.findByRole('menu');
}

/** Take the entry `name` from the menu of `trigger`, and wait until the menu left; a choice of one
 * of several (`menuitemradio`) leaves it open. */
export async function takeFromMenu(
	trigger: HTMLElement,
	name: string | RegExp,
	role: 'menuitem' | 'menuitemradio' = 'menuitem'
): Promise<void> {
	const menu = await openMenu(trigger);
	await userEvent.click(within(menu).getByRole(role, { name }));
	if (role === 'menuitem') await left(menu);
}
