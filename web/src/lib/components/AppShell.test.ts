import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { userPrefersMode } from 'mode-watcher';
import { createRawSnippet, tick } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { getLocale, LANGUAGE_NAMES, locales } from '#lib/i18n.ts';
import { summaryOf } from '#lib/testing/documents.ts';
import { left, openMenu, takeFromMenu } from '#lib/testing/layers.ts';
import { signIn } from '#lib/testing/session.ts';
import { badgeLabel, inbox } from '#lib/inbox.svelte.ts';
import { offerPageSearch } from '#lib/page-search.ts';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { href, SETTINGS } from '#lib/sections.ts';
import { session } from '#lib/session.svelte.ts';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import AppShell from './AppShell.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const children = createRawSnippet(() => ({ render: () => '<p>content</p>' }));

afterEach(async () => {
	session.clear();
	phone.override(null);
	scope.set(false);
	// The shell reacts to the reach in an effect: let it run within this test.
	await tick();
	inbox.summary = null;
});

function mainNavigation() {
	// The header holds the wide navigation; the narrow one lives in a closed sheet.
	return screen.getByRole('navigation', { name: m.nav_main() });
}

describe('AppShell', () => {
	it('shows users their areas without the admin areas', () => {
		signIn('user');
		render(AppShell, { children });
		const nav = mainNavigation();
		expect(within(nav).getByRole('link', { name: m.nav_documents() })).toBeTruthy();
		expect(within(nav).queryByRole('link', { name: m.nav_users() })).toBeNull();
		expect(within(nav).queryByRole('link', { name: m.nav_master_data() })).toBeNull();
	});

	it('shows admins the admin areas', () => {
		signIn('admin');
		render(AppShell, { children });
		const nav = mainNavigation();
		expect(within(nav).getByRole('link', { name: m.nav_users() }).getAttribute('href')).toBe(
			'/ui/admin/users'
		);
		expect(within(nav).getByRole('link', { name: m.nav_master_data() })).toBeTruthy();
	});

	it('marks the current area', () => {
		signIn('user');
		render(AppShell, { children });
		const inbox = within(mainNavigation()).getByRole('link', { name: m.nav_inbox() });
		expect(inbox.getAttribute('aria-current')).toBe('page');
	});

	it('lists the inbox first and offers the search in the header', () => {
		signIn('admin');
		render(AppShell, { children });
		const links = within(mainNavigation()).getAllByRole('link');
		expect(links.map((link) => link.getAttribute('href'))).toEqual([
			'/ui/inbox',
			'/ui/documents',
			'/ui/spaces',
			'/ui/rules',
			'/ui/webhooks',
			'/ui/admin/master-data',
			'/ui/admin/users',
			'/ui/system'
		]);
		expect(screen.getByRole('search')).toBeTruthy();
		expect(screen.getByRole('searchbox', { name: m.header_search_label() })).toBeTruthy();
	});

	it("shows the documents page's own search field from the magnifier, there", async () => {
		signIn('admin');
		render(AppShell, { children });
		const magnifier = screen.getByRole('link', { name: m.header_search_label() });
		expect(magnifier.getAttribute('href')).toBe('/ui/documents#search');
		const show = vi.fn();
		const withdraw = offerPageSearch(show);
		const click = new MouseEvent('click', { bubbles: true, cancelable: true });
		magnifier.dispatchEvent(click);
		expect(show).toHaveBeenCalledOnce();
		expect(click.defaultPrevented).toBe(true);
		withdraw();
		const elsewhere = new MouseEvent('click', { bubbles: true, cancelable: true });
		magnifier.addEventListener('click', (event) => event.preventDefault(), { once: true });
		magnifier.dispatchEvent(elsewhere);
		expect(show).toHaveBeenCalledOnce();
	});

	it('separates the work from running Lekto, also for users', () => {
		signIn('user');
		render(AppShell, { children });
		const nav = mainNavigation();
		const links = within(nav).getAllByRole('link');
		expect(links.map((link) => link.getAttribute('href'))).toEqual([
			'/ui/inbox',
			'/ui/documents',
			'/ui/spaces',
			'/ui/rules',
			'/ui/webhooks',
			'/ui/system'
		]);
		// The line stands after the webhooks.
		const line = nav.querySelector('[data-slot="separator"]');
		expect(line?.previousElementSibling?.getAttribute('href')).toBe('/ui/webhooks');
		// Below xl the second group stands behind "More"; from xl each link (in its wrapper).
		const next = line?.nextElementSibling;
		expect((next?.matches('a') ? next : next?.querySelector('a'))?.getAttribute('href')).toBe(
			'/ui/system'
		);
	});

	it('shows the logo with its icon', () => {
		signIn('user');
		render(AppShell, { children });
		const logo = screen.getByRole('img', { name: m.app_name() });
		expect(logo.querySelector('svg')).toBeTruthy();
		expect(logo.textContent?.trim()).toBe('lekto');
	});

	it('counts what is open in the inbox, coloured by the worst lane', async () => {
		signIn('user');
		const counts = { new: 1, review: 2, intervene: 1, processing: 1, done: 7 };
		inbox.summary = summaryOf(counts);
		render(AppShell, { children });
		const badge = within(mainNavigation()).getByRole('img', { name: badgeLabel(inbox.summary) });
		expect(badge.textContent?.trim()).toBe('5');
		expect(badge.dataset.tone).toBe('red');
		expect(badge.className).toContain('bg-lane-red');
		expect(badge.className).toContain('text-lane-red-foreground');

		inbox.summary = summaryOf({ processing: 1, done: 7 });
		await tick();
		const grey = within(mainNavigation()).getByRole('img', { name: badgeLabel(inbox.summary) });
		expect(grey.dataset.tone).toBe('grey');
		expect(grey.className).toContain('bg-lane-running');

		inbox.summary = summaryOf({ done: 7 });
		await tick();
		expect(within(mainNavigation()).queryByRole('img')).toBeNull();
	});

	it('counts the inbox anew when the reach switches, not on first sight', async () => {
		signIn('admin');
		const refresh = vi.spyOn(inbox, 'refresh').mockResolvedValue();
		render(AppShell, { children });
		await tick();
		expect(refresh).not.toHaveBeenCalled();
		scope.set(true);
		await tick();
		expect(refresh).toHaveBeenCalledOnce();
	});

	it('offers a skip link and the account menu', () => {
		signIn('user');
		render(AppShell, { children });
		expect(screen.getByRole('link', { name: m.skip_to_content() }).getAttribute('href')).toBe(
			'#main'
		);
		expect(screen.getByRole('button', { name: m.account_menu({ username: 'john' }) })).toBeTruthy();
		expect(screen.getByText('content')).toBeTruthy();
	});

	it('keeps language and theme in the account menu (web/DESIGN.md, "Navigation")', async () => {
		phone.override(false);
		signIn('user');
		render(AppShell, { children });
		expect(screen.queryByRole('button', { name: m.theme_label() })).toBeNull();
		const menu = await openMenu(
			screen.getByRole('button', { name: m.account_menu({ username: 'john' }) })
		);
		expect(within(menu).getAllByRole('menuitemradio').length).toBeGreaterThanOrEqual(5);
		expect(within(menu).getByText(m.theme_label())).toBeTruthy();
		expect(within(menu).getByText(m.language_label())).toBeTruthy();
	});

	it('leads from the account menu to the settings', async () => {
		phone.override(false);
		signIn('user');
		render(AppShell, { children });
		await takeFromMenu(
			screen.getByRole('button', { name: m.account_menu({ username: 'john' }) }),
			SETTINGS.label()
		);
		expect(goto).toHaveBeenCalledWith(href(SETTINGS));
	});

	it('moves the account into the navigation sheet on a phone', async () => {
		phone.override(true);
		signIn('admin');
		render(AppShell, { children });
		expect(screen.queryByRole('button', { name: m.theme_label() })).toBeNull();
		expect(screen.queryByRole('button', { name: /Sprache:|Language:/ })).toBeNull();
		expect(screen.queryByRole('button', { name: m.account_menu({ username: 'john' }) })).toBeNull();
		await fireEvent.click(screen.getByRole('button', { name: m.nav_open() }));
		const sheet = await screen.findByRole('dialog');
		// Named as what it is, not by the logo's words.
		expect(sheet.getAttribute('aria-labelledby')).toBeTruthy();
		expect(screen.getByRole('dialog', { name: m.nav_main() })).toBe(sheet);
		expect(within(sheet).getByText('john')).toBeTruthy();
		expect(within(sheet).getByText(m.role_admin())).toBeTruthy();
		expect(within(sheet).getByRole('switch', { name: new RegExp(m.all_users()) })).toBeTruthy();
		const links = within(sheet).getAllByRole('link');
		expect(links.map((link) => link.getAttribute('href'))).toEqual([
			'/ui/inbox',
			'/ui/documents',
			'/ui/spaces',
			'/ui/rules',
			'/ui/webhooks',
			'/ui/admin/master-data',
			'/ui/admin/users',
			'/ui/system',
			'/api/v1/docs'
		]);
		// The rows below the navigation are a finger tall, as those above.
		for (const row of [
			within(sheet).getByRole('button', { name: SETTINGS.label() }),
			within(sheet).getByRole('link', { name: new RegExp(m.api_docs()) }),
			within(sheet).getByRole('button', { name: m.sign_out() })
		]) {
			expect(row.className.split(' ')).toEqual(expect.arrayContaining(['h-11', 'text-sm']));
		}
		const language = within(sheet).getByRole('group', { name: m.language_label() });
		expect(
			within(language)
				.getAllByRole('button')
				.map((b) => b.textContent?.trim())
		).toEqual(locales.map((locale) => LANGUAGE_NAMES[locale]));
		const theme = within(sheet).getByRole('group', { name: m.theme_label() });
		expect(
			within(theme)
				.getAllByRole('button')
				.map((b) => b.getAttribute('aria-label'))
		).toEqual([m.theme_light(), m.theme_dark(), m.theme_system()]);
		expect(within(sheet).getByRole('button', { name: SETTINGS.label() })).toBeTruthy();
		expect(within(sheet).getByRole('button', { name: m.sign_out() })).toBeTruthy();
		// Not in the phone's layout: no way to the keyboard shortcuts.
		expect(within(sheet).queryByText(m.shortcuts_title())).toBeNull();
	});

	it('closes the sheet on the way to an area or to the settings', async () => {
		phone.override(true);
		signIn('user');
		render(AppShell, { children });
		const sheet = async () => {
			await userEvent.click(screen.getByRole('button', { name: m.nav_open() }));
			return within(await screen.findByRole('dialog', { name: m.nav_main() }));
		};
		const documents = (await sheet()).getByRole('link', { name: m.nav_documents() });
		documents.addEventListener('click', (event) => event.preventDefault());
		await userEvent.click(documents);
		await left('dialog');
		await userEvent.click((await sheet()).getByRole('button', { name: SETTINGS.label() }));
		await left('dialog');
		expect(goto).toHaveBeenLastCalledWith(href(SETTINGS));
	});

	it('takes the theme and the language chosen in the sheet on a phone', async () => {
		phone.override(true);
		signIn('user');
		const reload = vi.fn();
		vi.stubGlobal('location', { ...window.location, reload });
		render(AppShell, { children });
		await userEvent.click(screen.getByRole('button', { name: m.nav_open() }));
		const sheet = await screen.findByRole('dialog');
		const press = (name: string) => userEvent.click(within(sheet).getByRole('button', { name }));
		await press(m.theme_dark());
		expect(userPrefersMode.current).toBe('dark');
		await press(m.theme_system());
		expect(userPrefersMode.current).toBe('system');
		expect(reload).not.toHaveBeenCalled();
		// The page loads anew in the language.
		const other = locales.find((locale) => locale !== getLocale())!;
		await press(LANGUAGE_NAMES[other]);
		expect(getLocale()).toBe(other);
		expect(reload).toHaveBeenCalledOnce();
	});

	it('leads to the keyboard shortcuts from the account menu on a tablet', async () => {
		phone.override(false);
		signIn('user');
		render(AppShell, { children });
		const menu = await openMenu(
			screen.getByRole('button', { name: m.account_menu({ username: 'john' }) })
		);
		await fireEvent.click(within(menu).getByRole('menuitem', { name: m.shortcuts_title() }));
		expect(shortcutsDialog.open).toBe(true);
		shortcutsDialog.open = false;
	});

	it('keeps the sheet to the navigation on a tablet, and the account in the header', async () => {
		phone.override(false);
		signIn('user');
		render(AppShell, { children });
		expect(screen.getByRole('button', { name: m.account_menu({ username: 'john' }) })).toBeTruthy();
		await fireEvent.click(screen.getByRole('button', { name: m.nav_open() }));
		const sheet = await screen.findByRole('dialog');
		expect(within(sheet).queryByText('john')).toBeNull();
		expect(within(sheet).queryByRole('button', { name: m.sign_out() })).toBeNull();
		expect(within(sheet).getAllByRole('link')).toHaveLength(6);
	});

	it('marks the menu button on a phone when an admin sees all users', async () => {
		phone.override(true);
		signIn('admin');
		scope.set(true);
		render(AppShell, { children });
		expect(screen.getByRole('button', { name: m.nav_open_all_users() })).toBeTruthy();
		scope.set(false);
		await tick();
		expect(screen.getByRole('button', { name: m.nav_open() })).toBeTruthy();
	});

	it('links the API documentation from the account menu, in a new tab', async () => {
		signIn('user');
		render(AppShell, { children });
		const menu = await openMenu(
			screen.getByRole('button', { name: m.account_menu({ username: 'john' }) })
		);
		const docs = within(menu).getByRole('menuitem', {
			name: `${m.api_docs()} (${m.opens_in_new_tab()})`
		});
		expect(docs.tagName).toBe('A');
		expect(docs.getAttribute('href')).toBe('/api/v1/docs');
		expect(docs.getAttribute('target')).toBe('_blank');
		expect(docs.getAttribute('rel')).toBe('noopener noreferrer');
	});

	it('names the version of Lekto at the end of the account menu', async () => {
		signIn('user');
		session.version = '0.8.0';
		render(AppShell, { children });
		const menu = await openMenu(
			screen.getByRole('button', { name: m.account_menu({ username: 'john' }) })
		);
		const version = within(menu).getByText(m.lekto_version({ version: '0.8.0' }));
		expect(menu.lastElementChild).toBe(version);
		expect(version.getAttribute('role')).toBeNull(); // no item to choose
	});

	it('names the version of Lekto at the end of the sheet on a phone', async () => {
		phone.override(true);
		signIn('user');
		session.version = '0.8.0';
		render(AppShell, { children });
		await fireEvent.click(screen.getByRole('button', { name: m.nav_open() }));
		const sheet = await screen.findByRole('dialog');
		const version = within(sheet).getByText(m.lekto_version({ version: '0.8.0' }));
		const sign = within(sheet).getByRole('button', { name: m.sign_out() });
		expect(sign.compareDocumentPosition(version) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
	});
});
