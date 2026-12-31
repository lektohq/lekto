// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { left } from '#lib/testing/layers.ts';
import { signIn } from '#lib/testing/session.ts';
import ShortcutsDialog from './ShortcutsDialog.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	shortcutsDialog.open = false;
	session.clear();
});

/** The titles of the dialog's areas, in order. */
function areas(): string[] {
	const dialog = screen.getByRole('dialog', { name: m.shortcuts_title() });
	return within(dialog)
		.getAllByRole('heading', { level: 3 })
		.map((heading) => heading.textContent ?? '');
}

describe('the dialog "Tastenkürzel"', () => {
	it('lists the areas of the page first and marks them', async () => {
		signIn('user');
		goTo('/ui/documents/d1');
		shortcutsDialog.open = true;
		render(ShortcutsDialog);
		expect(areas()).toEqual([
			m.shortcuts_area_document(),
			m.shortcuts_area_viewer(),
			m.shortcuts_area_everywhere(),
			m.shortcuts_area_lists(),
			m.shortcuts_area_dialogs()
		]);
		expect(screen.getAllByText(m.shortcuts_this_page())).toHaveLength(2);
		// Its list takes the focus, not the link in its footer: the keys scroll it.
		const dialog = screen.getByRole('dialog', { name: m.shortcuts_title() });
		await waitFor(() =>
			expect(document.activeElement).toBe(
				within(dialog).getByRole('region', { name: m.shortcuts_title() })
			)
		);
		// The admins' areas only for admins.
		expect(screen.queryByText(m.nav_users())).toBeNull();
	});

	it.each([
		['/ui/inbox', [m.keys_inbox_tabs(), m.inbox_seen(), m.keys_list_choose()], [m.keys_filters()]],
		['/ui/documents', [m.keys_list_choose(), m.keys_filters()], [m.inbox_seen()]],
		['/ui/spaces', [m.keys_list_choose(), m.inbox_seen()], []]
	])('lists on %s only the keys of the lists that act there', (path, shown, hidden) => {
		signIn('user');
		goTo(path);
		shortcutsDialog.open = true;
		render(ShortcutsDialog);
		const lists = within(screen.getByRole('region', { name: m.shortcuts_area_lists() }));
		for (const label of [m.keys_list_next(), ...shown]) {
			expect(lists.getByText(label)).toBeTruthy();
		}
		for (const label of hidden) expect(lists.queryByText(label)).toBeNull();
	});

	it('says whether the shortcuts of one key act, and leads to the switch', async () => {
		signIn('admin');
		goTo('/ui/spaces');
		session.characterKeys = false;
		shortcutsDialog.open = true;
		render(ShortcutsDialog);
		expect(areas()[0]).toBe(m.shortcuts_area_everywhere());
		expect(screen.queryByText(m.shortcuts_this_page())).toBeNull();
		expect(screen.getByText(m.nav_users())).toBeTruthy();
		expect(screen.getByText(m.shortcuts_character_keys_off(), { exact: false })).toBeTruthy();
		const change = screen.getByRole('link', { name: m.shortcuts_change() });
		expect(change.getAttribute('href')).toBe('/ui/settings?tab=profile#shortcuts');
		// Those of one key stand muted; ⌘↵ acts.
		const row = (label: string) => screen.getByText(label).closest('div');
		expect(row(m.keys_list_next())?.className).toContain('opacity-50');
		expect(row(m.keys_dialog_submit())?.className).not.toContain('opacity-50');
		// Followed, the dialog gets out of the way.
		change.addEventListener('click', (event) => event.preventDefault());
		await fireEvent.click(change);
		expect(shortcutsDialog.open).toBe(false);
	});

	it('shows the ways to press a shortcut, of a long run the first and the last', () => {
		signIn('user');
		goTo('/ui/inbox');
		shortcutsDialog.open = true;
		render(ShortcutsDialog);
		const keys = (label: string) =>
			[...screen.getByText(label).nextElementSibling!.children].map((key) =>
				key.textContent?.trim()
			);
		expect(keys(m.keys_document_tabs())).toEqual(['1', '2', '3']);
		expect(keys(m.keys_inbox_tabs())).toEqual(['1', '…', '6']);
		// Two keys one after the other.
		expect(keys(m.nav_spaces())).toEqual(['G', m.shortcuts_then(), 'S']);
	});

	it('closes with "Done"', async () => {
		signIn('user');
		shortcutsDialog.open = true;
		render(ShortcutsDialog);
		await fireEvent.click(screen.getByRole('button', { name: m.shortcuts_done() }));
		await left('dialog');
	});

	it('names the keys of every shortcut to a screen reader', () => {
		signIn('user');
		goTo('/ui/documents');
		shortcutsDialog.open = true;
		render(ShortcutsDialog);
		const dialog = screen.getByRole('dialog', { name: m.shortcuts_title() });
		const entries = [...dialog.querySelectorAll('dd')];
		expect(entries.length).toBeGreaterThan(0);
		for (const entry of entries) {
			const clone = entry.cloneNode(true) as HTMLElement;
			clone.querySelectorAll('[aria-hidden="true"]').forEach((hidden) => hidden.remove());
			const spoken = (clone.textContent ?? '').replaceAll(m.shortcuts_then(), '').trim();
			expect(spoken, entry.parentElement?.textContent ?? '').not.toBe('');
		}
	});
});
