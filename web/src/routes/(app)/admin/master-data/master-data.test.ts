import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, masterData, type Routes } from '#lib/testing/api.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { left, takeFromMenu } from '#lib/testing/layers.ts';
import { contactOf, documentTypeOf, fieldOf, proposalOf } from '#lib/testing/master-data.ts';
import { presetPreviewOf, presetThingOf } from '#lib/testing/presets.ts';
import { settled } from '#lib/testing/time.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { signIn } from '#lib/testing/session.ts';
import { MANAGED_KINDS, type Right } from '#lib/token-rights.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		...masterData(),
		'GET /api/v1/proposals': () => [proposalOf(), proposalOf({ id: 'p2', name: 'Beispiel' })],
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

afterEach(() => {
	events.stop();
	masterDataDialogs.closeAll();
	session.clear();
	phone.override(null);
});

describe('the master data page', () => {
	it('has the tab of the proposals, with how many are open, for who may create a kind', async () => {
		goTo('/ui/admin/master-data?tab=proposals');
		signIn('user', { roles: ['manage:contacts_create'] });
		serve();
		render(Page);
		const tabs = screen.getByRole('navigation', { name: m.nav_master_data() });
		const tab = within(tabs).getByRole('link', { name: new RegExp(m.master_proposals()) });
		expect(tab.getAttribute('aria-current')).toBe('page');
		expect(await within(tab).findByText('2')).toBeTruthy();
		expect(screen.getByRole('searchbox').getAttribute('placeholder')).toBe(
			m.master_search_proposals()
		);
		// Proposals are created from their row: no button to add one in the head.
		expect(screen.queryByRole('button', { name: m.master_add_contact() })).toBeNull();
		expect(await screen.findByText('Beispiel')).toBeTruthy();
	});

	it('counts the open proposals anew once one changed', async () => {
		goTo('/ui/admin/master-data?tab=contacts');
		signIn('admin');
		const send = streamEvents();
		let open = [proposalOf(), proposalOf({ id: 'p2', name: 'Beispiel' })];
		serve({ 'GET /api/v1/proposals': () => open });
		render(Page);
		const tab = screen.getByRole('link', { name: new RegExp(m.master_proposals()) });
		expect(await within(tab).findByText('2')).toBeTruthy();
		open = open.slice(1);
		send('proposal.changed');
		expect(await within(tab).findByText('1')).toBeTruthy();
	});

	it('sorts a list by the most documents, from its first page, and the next time too', async () => {
		signIn('admin');
		// More than one page of them; the last by name has the most documents.
		const contacts = Array.from({ length: 27 }, (_, i) =>
			contactOf({ id: `c${i}`, name: `Muster ${i + 10}`, document_count: i })
		);
		serve(masterData({ contacts }));
		const first = () => screen.getAllByText(/^Muster /)[0].textContent?.trim();
		goTo('/ui/admin/master-data?tab=contacts&page=2');
		const { unmount } = render(Page);
		await waitFor(() => expect(first()).toBe('Muster 35'));
		await takeFromMenu(
			screen.getByRole('button', { name: m.sort_current({ label: m.master_sort_name() }) }),
			m.master_sort_documents(),
			'menuitemradio'
		);
		await waitFor(() => expect(first()).toBe('Muster 36'));
		expect(testPage.url.search).toBe('?tab=contacts&sort=documents');
		unmount();
		goTo('/ui/admin/master-data?tab=contacts');
		render(Page);
		await waitFor(() => expect(first()).toBe('Muster 36'));
	});

	it('searches the fields for what is typed on their tab', async () => {
		goTo('/ui/admin/master-data?tab=fields');
		signIn('admin');
		serve(
			masterData({
				fields: [fieldOf({ id: 'f1', name: 'Betrag' }), fieldOf({ id: 'f2', name: 'Zähler' })]
			})
		);
		render(Page);
		expect(await screen.findByText('Zähler')).toBeTruthy();
		await userEvent.type(screen.getByRole('searchbox'), 'betr');
		await waitFor(() => expect(screen.queryByText('Zähler')).toBeNull());
		expect(screen.getByText('Betrag')).toBeTruthy();
	});

	it.each([
		['the kind the tab shows', '&kind=topics', 'topics'],
		['a kind to choose first', '', 'any-tag']
	])('adds a tag of %s', async (_, shown, kind) => {
		goTo(`/ui/admin/master-data?tab=tags${shown}`);
		signIn('admin');
		serve();
		render(Page);
		await userEvent.click(screen.getByRole('button', { name: m.master_add_tag() }));
		expect(masterDataDialogs.request).toMatchObject({ kind, item: null });
	});

	it('lists what a preset brought once it is imported', async () => {
		goTo('/ui/admin/master-data?tab=document-types');
		signIn('admin');
		let imported = false;
		serve({
			'GET /api/v1/document-types': () =>
				imported ? [documentTypeOf({ id: 'k1', name: 'Rechnung' })] : [],
			'GET /api/v1/lenses': () => [],
			'GET /api/v1/presets': () => [],
			'POST /api/v1/presets/preview': () => presetPreviewOf([presetThingOf()]),
			'POST /api/v1/presets/import': () => {
				imported = true;
				return {
					things: [{ kind: 'document_type', name: 'Rechnung', id: 'k1', action: 'created' }],
					refused: [],
					secrets: []
				};
			}
		});
		render(Page);
		const user = userEvent.setup();
		await user.click(screen.getByRole('button', { name: m.preset_import() }));
		await user.click(await screen.findByRole('button', { name: m.preset_way_paste() }));
		await user.type(screen.getByRole('textbox', { name: m.preset_yaml() }), 'document_types:');
		await user.click(screen.getByRole('button', { name: m.preset_to_preview() }));
		await user.click(await screen.findByRole('button', { name: m.preset_apply() }));
		await left('dialog');
		expect(await screen.findByText('Rechnung')).toBeTruthy();
	});

	it.each(['contacts', 'document-types', 'tags', 'fields'])(
		'counts the documents of all users while an admin includes them, and only then (%s)',
		async (tab) => {
			goTo(`/ui/admin/master-data?tab=${tab}`);
			signIn('admin');
			serve();
			render(Page);
			await followsReach(fetchMock);
		}
	);

	it('leaves it out for who may create only fields', () => {
		goTo('/ui/admin/master-data?tab=proposals');
		signIn('user', { roles: ['manage:fields_create'] });
		serve();
		render(Page);
		const tabs = screen.getByRole('navigation', { name: m.nav_master_data() });
		expect(within(tabs).queryByRole('link', { name: new RegExp(m.master_proposals()) })).toBeNull();
	});
});

/** The tabs a user sees and the button that adds to each, by the right of the kind: a tab of tags
 * adds for who may create any kind of tag, as the contact groups go with the contacts and the type
 * groups with the document types. */
describe('the master data page by the rights of the user', () => {
	const TABS = {
		contacts: { label: m.master_contacts, add: m.master_add_contact, kinds: ['contacts'] },
		'document-types': { label: m.master_types, add: m.master_add_type, kinds: ['document_types'] },
		tags: {
			label: m.master_tags,
			add: m.master_add_tag,
			kinds: ['contacts', 'document_types', 'tags']
		},
		fields: { label: m.master_fields, add: m.master_add_field, kinds: ['fields'] }
	} as const;

	function open(tab: string, roles: Right[], role: 'user' | 'admin' = 'user') {
		goTo(`/ui/admin/master-data?tab=${tab}`);
		signIn(role, { roles });
		serve();
		return render(Page);
	}

	const links = () =>
		within(screen.getByRole('navigation', { name: m.nav_master_data() }))
			.getAllByRole('link')
			.map((link) => link.getAttribute('href'));

	it.each(MANAGED_KINDS)('lets who may create $kind add to that kind only', async (kind) => {
		for (const [tab, { add, kinds }] of Object.entries(TABS)) {
			const view = open(tab, [kind.create]);
			// The page stands, with a tab for each kind; proposals only for who decides them.
			const decides = kind.kind !== 'fields';
			expect(links()).toEqual(
				['contacts', 'document-types', 'tags', 'fields', ...(decides ? ['proposals'] : [])].map(
					(value) => `?tab=${value}`
				)
			);
			expect(screen.queryByRole('button', { name: add() }) !== null, `${kind.kind} on ${tab}`).toBe(
				(kinds as readonly string[]).includes(kind.kind)
			);
			expect(screen.queryByText(m.master_data_no_right())).toBeNull();
			view.unmount();
			cleanup();
		}
	});

	it('offers a tag, on the tab of tags, to who may create the kind the tab shows', () => {
		// Each kind of tag goes with a kind of master data: a contact group with the contacts, a
		// type group with the document types, a topic and a document tag with the tags.
		const SHOWN = {
			'': ['manage:contacts_create', 'manage:document_types_create', 'manage:tags_create'],
			tags: ['manage:tags_create'],
			topics: ['manage:tags_create'],
			'contact-groups': ['manage:contacts_create'],
			'type-groups': ['manage:document_types_create']
		};
		const rights = MANAGED_KINDS.map(({ create }) => create);
		expect(rights).toHaveLength(4);
		for (const [shown, creating] of Object.entries(SHOWN)) {
			for (const right of rights) {
				goTo(`/ui/admin/master-data?tab=tags${shown ? `&kind=${shown}` : ''}`);
				signIn('user', { roles: [right] });
				serve();
				const view = render(Page);
				expect(
					screen.queryByRole('button', { name: m.master_add_tag() }) !== null,
					`${shown || 'every kind'} with ${right}`
				).toBe((creating as string[]).includes(right));
				view.unmount();
				cleanup();
			}
		}
	});

	it.each([
		['wider', false, 'f1'],
		['on a phone', true, 'f2']
	])(
		'%s, gives the focus to the button of a new item once one is deleted',
		async (_, small, id) => {
			phone.override(small);
			goTo('/ui/admin/master-data?tab=fields');
			signIn('admin');
			serve();
			render(Page);
			const button = await screen.findByRole('button', { name: m.master_add_field() });
			masterDataDialogs.deleted(id);
			await waitFor(() => expect(document.activeElement).toBe(button));
		}
	);

	it('shows no page to who may create no kind, though a role gives an operation', () => {
		for (const roles of [[], ['manage:intake'], ['manage:system']] as Right[][]) {
			open('contacts', roles);
			expect(screen.getByText(m.master_data_no_right())).toBeTruthy();
			expect(screen.queryByRole('navigation', { name: m.nav_master_data() })).toBeNull();
			expect(screen.queryByRole('button', { name: m.preset_import() })).toBeNull();
			cleanup();
		}
	});

	it('shows the identifiers to admins only, and asks for the proposals only where it decides', async () => {
		open('contacts', ['manage:contacts_create']);
		expect(links()).not.toContain('?tab=identifiers');
		cleanup();
		open('contacts', [], 'admin');
		expect(links()).toEqual(
			['contacts', 'document-types', 'tags', 'fields', 'identifiers', 'proposals'].map(
				(value) => `?tab=${value}`
			)
		);
		expect(await screen.findByRole('button', { name: m.preset_import() })).toBeTruthy();
		cleanup();
		const asked = () => calls(fetchMock).filter((call) => call.startsWith('GET /api/v1/proposals'));
		open('fields', ['manage:fields_create']);
		expect(await screen.findByRole('button', { name: m.master_add_field() })).toBeTruthy();
		await settled();
		expect(asked()).toEqual([]);
		cleanup();
		open('contacts', ['manage:tags_create']);
		await waitFor(() => expect(asked()).not.toEqual([]));
	});

	it('leaves an unnamed tab, and the identifiers of a user, to the first tab', () => {
		open('identifiers', ['manage:contacts_create']);
		expect(
			screen
				.getByRole('navigation', { name: m.nav_master_data() })
				.querySelector('[aria-current="page"]')
				?.getAttribute('href')
		).toBe('?tab=contacts');
	});
});
