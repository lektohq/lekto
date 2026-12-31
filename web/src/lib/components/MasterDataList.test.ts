import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { desktop } from '#lib/desktop.svelte.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import MasterDataList from './MasterDataList.svelte';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, holdReads, masterData, noContent, problem, calls } from '#lib/testing/api.ts';
import {
	contactOf,
	documentTypeOf,
	fieldOf,
	identifierOf,
	tagAt,
	tagOf
} from '#lib/testing/master-data.ts';
import { pipelineOf } from '#lib/testing/pipeline.ts';
import { signIn } from '#lib/testing/session.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { left } from '#lib/testing/layers.ts';
import { goto } from '$app/navigation';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

const tag = (
	id: string,
	path: string[],
	parent: string | null,
	scope: Parameters<typeof tagOf>[0]['scope']
) => tagAt(id, path, parent, { scope, assignment: 'manual', shown: false });

const contact = (
	id: string,
	name: string,
	extra: Omit<Parameters<typeof contactOf>[0], 'id'> = {}
) => contactOf({ id, name, document_count: 0, ...extra });

const CONTACTS = [
	contact('c1', 'Nord Muster Versicherungsgruppe', {
		aliases: ['Nord Muster Krankenversicherung AG', 'Nord Muster Leben AG'],
		group_ids: ['g2'],
		topic_ids: ['p1', 'p2', 'p3'],
		document_count: 104
	}),
	contact('c2', 'Sparkasse Musterstadt', {
		identifiers: [
			identifierOf('iban', 'DE02120300000000202051'),
			identifierOf('customer_number', '4711', { source: 'rejected' })
		],
		group_ids: ['g3']
	}),
	contact('c3', 'Stadtwerke', { aliases: ['SWM'] })
];

/** The master data the list reads: the contacts and their groups, unless `given` says other. */
function serve(given: Parameters<typeof masterData>[0] = {}) {
	fetchMock = fakeApi(
		masterData({
			contacts: CONTACTS,
			tags: [
				tag('g1', ['Insurer'], null, 'contact'),
				tag('g2', ['Insurer', 'Health insurer'], 'g1', 'contact'),
				tag('g3', ['Bank'], null, 'contact')
			],
			...given
		})
	);
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	testPage.url = new URL('http://lekto/ui/admin/master-data?tab=contacts');
	vi.mocked(goto).mockReset();
	serve();
});

afterEach(() => {
	phone.override(null);
	desktop.override(null);
	masterDataDialogs.close();
	session.clear();
});

describe('MasterDataList', () => {
	it('tells under a contact’s name its groups, aliases, identifiers and topics', async () => {
		render(MasterDataList, { kind: 'contacts' });
		const nord = (await screen.findByText('Nord Muster Versicherungsgruppe')).closest('li')!;
		expect(within(nord).getByText('Health insurer')).toBeTruthy();
		expect(
			within(nord).getByText(
				m.master_alias_more({ alias: 'Nord Muster Krankenversicherung AG', count: 1 })
			)
		).toBeTruthy();
		expect(within(nord).getByText(m.master_topics_many({ count: 3 }))).toBeTruthy();
		const sparkasse = screen.getByText('Sparkasse Musterstadt').closest('li')!;
		// A rejected one does not count.
		expect(within(sparkasse).getByText(m.master_identifier_one())).toBeTruthy();
		expect(
			within(nord).getByRole('link', { name: m.master_documents({ count: '104' }) })
		).toBeTruthy();
	});

	it('offers who may create contacts but not maintain them to view one, not to edit it', async () => {
		signIn('user', { roles: ['manage:contacts_create'] });
		render(MasterDataList, { kind: 'contacts' });
		const name = 'Sparkasse Musterstadt';
		expect(await screen.findByRole('button', { name: m.master_view({ name }) })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.master_edit({ name }) })).toBeNull();
	});

	it('finds contacts by alias and by an identifier written with spaces', async () => {
		const { rerender } = render(MasterDataList, { kind: 'contacts', query: 'swm' });
		expect(await screen.findByText('Stadtwerke')).toBeTruthy();
		expect(screen.queryByText('Sparkasse Musterstadt')).toBeNull();
		await rerender({ query: 'DE02 1203 0000' });
		expect(screen.getByText('Sparkasse Musterstadt')).toBeTruthy();
		expect(screen.queryByText('Stadtwerke')).toBeNull();
	});

	it('lists the contacts of a group or one below it, as a link from the Tags tab asks', async () => {
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=contacts&group=g1');
		render(MasterDataList, { kind: 'contacts' });
		expect(await screen.findByText('Nord Muster Versicherungsgruppe')).toBeTruthy();
		expect(screen.queryByText('Sparkasse Musterstadt')).toBeNull();
		const label = m.master_filter_group({ name: 'Insurer' });
		await fireEvent.click(
			screen.getByRole('button', { name: m.master_filter_remove({ name: label }) })
		);
		expect(vi.mocked(goto)).toHaveBeenCalledWith('?tab=contacts', { reset: false });
	});

	it('ignores a filter that names no tag of its kind, and takes it out of the URL', async () => {
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=contacts&group=gone');
		render(MasterDataList, { kind: 'contacts' });
		expect(await screen.findByText('Nord Muster Versicherungsgruppe')).toBeTruthy();
		expect(screen.getByText('Sparkasse Musterstadt')).toBeTruthy();
		expect(screen.queryByRole('button', { name: /gone/ })).toBeNull();
		await waitFor(() =>
			expect(vi.mocked(goto)).toHaveBeenCalledWith('?tab=contacts', { replace: true, reset: false })
		);
	});

	it('tells a type’s description under its name, and nothing for a type without one', async () => {
		serve({
			'document-types': [
				documentTypeOf({ id: 't1', name: 'Rechnung', description: 'Eine Forderung' }),
				documentTypeOf({ id: 't2', name: 'Kündigung' })
			]
		});
		render(MasterDataList, { kind: 'document-types' });
		const invoice = (await screen.findByText('Rechnung')).closest('li')!;
		expect(within(invoice).getByText('Eine Forderung')).toBeTruthy();
		const notice = screen.getByText('Kündigung').closest('li')!;
		expect(notice.textContent?.replace(/\s+/g, ' ').trim()).toBe('Kündigung');
	});

	it('shows the page the link names, and the first again on a search', async () => {
		const many = Array.from({ length: 30 }, (_, index) =>
			contact(`m${index}`, `Kontakt ${String(index + 1).padStart(2, '0')}`)
		);
		serve({ contacts: many, tags: [] });
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=contacts&page=2');
		const { rerender } = render(MasterDataList, { kind: 'contacts' });
		expect(await screen.findByText('Kontakt 26')).toBeTruthy();
		expect(screen.queryByText('Kontakt 25')).toBeNull();
		expect(
			screen.getByText(m.pagination_range({ from: '26', to: '30', total: '30' }))
		).toBeTruthy();
		await fireEvent.click(screen.getByRole('button', { name: m.pagination_page({ page: '1' }) }));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=contacts', {});
		vi.mocked(goto).mockReset();
		await rerender({ query: 'Kontakt 0' });
		await waitFor(() =>
			expect(vi.mocked(goto)).toHaveBeenCalledWith('?tab=contacts', { replace: true, reset: false })
		);
	});

	it('puts the contacts with the most documents first when sorted so', async () => {
		serve({
			tags: [],
			contacts: [
				contact('c1', 'Nord', { document_count: 104 }),
				contact('c2', 'Sparkasse', { document_count: 5 }),
				contact('c3', 'Stadtwerke', { document_count: 300 })
			]
		});
		render(MasterDataList, { kind: 'contacts', sort: 'documents' });
		await screen.findByText('Nord');
		const names = screen
			.getAllByText(/^(Nord|Sparkasse|Stadtwerke)$/)
			.map((name) => name.textContent);
		expect(names).toEqual(['Stadtwerke', 'Nord', 'Sparkasse']);
	});

	it('on a desktop lines up a type’s groups and facts, the title pattern in full as tooltip', async () => {
		desktop.override(true);
		serve({
			'document-types': [
				documentTypeOf({
					id: 't1',
					name: 'Rechnung',
					description: 'Eine Forderung',
					group_ids: ['g9'],
					title_pattern: 'Rechnung {{ contact.name }}',
					relation_target: true,
					retention: { never: true },
					document_count: 3
				})
			],
			tags: [tag('g9', ['Geld'], null, 'document_type')],
			fields: [
				fieldOf({ id: 'f1', document_type_ids: ['t1'], required_document_type_ids: ['t1'] }),
				fieldOf({ id: 'f2', document_type_ids: ['t1'] }),
				fieldOf({ id: 'f3' })
			]
		});
		render(MasterDataList, { kind: 'document-types' });
		const row = (await screen.findByText('Rechnung')).closest('li')!;
		expect(within(row).getByText('Eine Forderung')).toBeTruthy();
		expect(within(row).getByText('Geld')).toBeTruthy();
		const fieldsText = m.master_fields_required({
			fields: m.master_fields_many({ count: 2 }),
			required: m.master_required_count({ count: 1 })
		});
		expect(within(row).getByText(fieldsText)).toBeTruthy();
		const pattern = within(row).getByText(m.master_title_pattern());
		expect(await tooltipOf(userEvent.setup(), pattern)).toBe('Rechnung {{ contact.name }}');
		expect(within(row).getByText(m.master_relation_target())).toBeTruthy();
		expect(
			within(row).getByText(m.retention_badge({ period: m.retention_for_good() }))
		).toBeTruthy();
		// Round as a contact's avatar, the shapes of every type where it has no icon.
		expect(row.querySelector('[data-type-avatar]')?.className).toContain('rounded-full');
	});

	it('on a phone tells the first group, how many more, and what the contact is', async () => {
		phone.override(true);
		serve({
			contacts: [contact('c9', 'Finanzamt', { group_ids: ['g1', 'g3'], aliases: ['FA'] })],
			tags: [tag('g1', ['Insurer'], null, 'contact'), tag('g3', ['Bank'], null, 'contact')]
		});
		render(MasterDataList, { kind: 'contacts' });
		const row = (await screen.findByText('Finanzamt')).closest('li')!;
		expect(within(row).getByText('Bank')).toBeTruthy();
		expect(within(row).queryByText('Insurer')).toBeNull();
		expect(within(row).getByText(m.master_groups_more({ count: 1 }))).toBeTruthy();
		expect(within(row).getByText(m.master_alias_short({ alias: 'FA' }))).toBeTruthy();
	});
});

describe('a contact changed in the background, opened from the list', () => {
	const NAME = 'Nord Muster Versicherungsgruppe';
	const REFUSED = () =>
		problem(409, { code: 'contact_changed_meanwhile', params: { contact: NAME } });

	/** The contact as the API has it (`stored()`), listed as `listed()`; the versions saving
	 * sent in `sent`. */
	function serveContact(stored: () => number, listed = stored) {
		const sent: (number | undefined)[] = [];
		fetchMock = fakeApi({
			...masterData(),
			'GET /api/v1/contacts': () => [contact('c1', NAME, { version: listed() })],
			'GET /api/v1/contacts/c1': () => contact('c1', NAME, { version: stored() }),
			'GET /api/v1/pipeline': () => pipelineOf(),
			'PATCH /api/v1/contacts/c1': async (request) => {
				const { version } = (await request.json()) as { version?: number };
				sent.push(version);
				return version === stored() ? contact('c1', NAME, { version: version + 1 }) : REFUSED();
			}
		});
		vi.stubGlobal('fetch', fetchMock);
		signIn('admin', { id: 'admin', username: 'admin' });
		render(MasterDataList, { kind: 'contacts' });
		render(WithDialogs);
		return sent;
	}

	async function open(user: ReturnType<typeof userEvent.setup>) {
		await user.click(await screen.findByRole('button', { name: m.master_edit({ name: NAME }) }));
		const dialog = await screen.findByRole('dialog');
		await within(dialog).findByDisplayValue(NAME);
		return dialog;
	}

	const lists = () =>
		calls(fetchMock).filter((call) => call.split('?')[0] === 'GET /api/v1/contacts').length;

	afterEach(() => session.clear());

	it('can be saved once it is opened again, as the refusal says', async () => {
		let stored = 3;
		const sent = serveContact(() => stored);
		const user = userEvent.setup();
		let dialog = await open(user);
		stored = 4; // a logo fetched, an alias learned: it changes while the dialog is open
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		const said = m.reason_contact_changed_meanwhile({ contact: NAME });
		await waitFor(() => expect(dialog.textContent).toContain(said));
		expect(sent).toEqual([3]);
		masterDataDialogs.close();
		await left('dialog');
		dialog = await open(user);
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(sent).toEqual([3, 4]));
	});

	it('is read by its id when opened, not taken as the list holds it', async () => {
		const sent = serveContact(
			() => 4,
			() => 3
		);
		const user = userEvent.setup();
		const dialog = await open(user);
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(sent).toEqual([4]));
	});

	it('has the list load again once saving is refused', async () => {
		let stored = 3;
		serveContact(() => stored);
		const user = userEvent.setup();
		const dialog = await open(user);
		stored = 4;
		const before = lists();
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		const said = m.reason_contact_changed_meanwhile({ contact: NAME });
		await waitFor(() => expect(dialog.textContent).toContain(said));
		await waitFor(() => expect(lists()).toBe(before + 1));
	});
});

describe('an item deleted in its dialog', () => {
	it.each([
		['contacts', 'contacts', () => contact('c9', 'Finanzamt')],
		['document-types', 'document-types', () => documentTypeOf({ id: 'd9', name: 'Finanzamt' })]
	] as const)(
		'is gone at once from the list of %s, before it loads again',
		async (kind, path, item) => {
			const user = userEvent.setup();
			signIn('admin', { id: 'admin', username: 'admin' });
			const stored = item();
			fetchMock = fakeApi({
				...masterData({ [path]: [stored] }),
				[`GET /api/v1/${path}/${stored.id}`]: () => stored,
				[`GET /api/v1/document-types/${stored.id}/fields`]: () => ({ fields: [] }),
				'GET /api/v1/pipeline': () => pipelineOf(),
				'GET /api/v1/rules': () => [],
				[`DELETE /api/v1/${path}/${stored.id}`]: () => noContent()
			});
			vi.stubGlobal('fetch', fetchMock);
			render(MasterDataList, { kind });
			render(WithDialogs);
			const name = 'Finanzamt';
			await user.click(await screen.findByRole('button', { name: m.master_edit({ name }) }));
			await user.click(await screen.findByRole('button', { name: m.master_delete({ name }) }));
			const ask = await screen.findByRole('alertdialog');
			holdReads(fetchMock);
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await left('dialog');
			expect(screen.queryByText(name)).toBeNull();
		}
	);
});

describe('what a link to a list asks for', () => {
	const topics = () =>
		serve({
			tags: [
				tag('p1', ['Arbeit'], null, 'topic'),
				tag('p2', ['Arbeit', 'Reisen'], 'p1', 'topic'),
				tag('g1', ['Insurer'], null, 'contact')
			],
			contacts: [
				contact('c1', 'Nord', { topic_ids: ['p2'], group_ids: ['g1'] }),
				contact('c2', 'Sparkasse')
			]
		});

	it.each([
		['a group', 'group=g1'],
		['a topic or one below it', 'topic=p1']
	])('lists only the contacts of %s', async (_, filter) => {
		topics();
		testPage.url = new URL(`http://lekto/ui/admin/master-data?tab=contacts&${filter}`);
		render(MasterDataList, { kind: 'contacts' });
		expect(await screen.findByText('Nord')).toBeTruthy();
		expect(screen.queryByText('Sparkasse')).toBeNull();
	});

	it('keeps the filter that names a tag while it takes the other out of the URL', async () => {
		topics();
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=contacts&group=g1&topic=gone');
		render(MasterDataList, { kind: 'contacts' });
		await waitFor(() =>
			expect(vi.mocked(goto)).toHaveBeenCalledWith('?tab=contacts&group=g1', {
				replace: true,
				reset: false
			})
		);
	});

	it('opens the document type it names', async () => {
		serve({ 'document-types': [documentTypeOf({ id: 't1', name: 'Rechnung' })] });
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=document-types&type=t1');
		render(MasterDataList, { kind: 'document-types' });
		await screen.findByText('Rechnung');
		expect(masterDataDialogs.request).toMatchObject({ kind: 'document-types', item: 't1' });
	});

	it('tells an empty list apart from one a search left nothing of', async () => {
		const { unmount, rerender } = render(MasterDataList, { kind: 'contacts' });
		await screen.findByText('Stadtwerke');
		await rerender({ query: 'Niemand' });
		expect(screen.getByText(m.assignment_none_found())).toBeTruthy();
		unmount();
		serve({ contacts: [] });
		render(MasterDataList, { kind: 'contacts' });
		expect(await screen.findByText(m.master_none())).toBeTruthy();
	});
});
