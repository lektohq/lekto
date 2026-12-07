// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { render, screen, within } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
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
		// The dialog takes the focus, not the link in its footer.
		await vi.waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('dialog', { name: m.shortcuts_title() }))
		);
		// The admins' areas only for admins.
		expect(screen.queryByText(m.nav_users())).toBeNull();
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
		expect(screen.getByRole('link', { name: m.shortcuts_change() }).getAttribute('href')).toBe(
			'/ui/settings?tab=profile#shortcuts'
		);
		// Those of one key stand muted; ⌘↵ acts.
		const row = (label: string) => screen.getByText(label).closest('div');
		expect(row(m.shortcut_list_next())?.className).toContain('opacity-50');
		expect(row(m.shortcut_dialog_submit())?.className).not.toContain('opacity-50');
	});
});
