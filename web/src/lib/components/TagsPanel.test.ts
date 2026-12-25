import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import type { Right } from '#lib/token-rights.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import TagsPanel from './TagsPanel.svelte';
import { fakeApi, holdReads, masterData, noContent, problem } from '#lib/testing/api.ts';
import { keptFor } from '#lib/testing/documents.ts';
import { documentTypeOf, tagAt, tagOf } from '#lib/testing/master-data.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { goto } from '$app/navigation';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

/** A tag with the counts of its kind and set as its kind is by default. */
function tag(
	id: string,
	path: string[],
	parent: string | null,
	scope: Parameters<typeof tagOf>[0]['scope'],
	extra: Partial<ReturnType<typeof tagOf>> = {}
) {
	const automatic = scope === 'document' || scope === 'topic';
	return tagAt(id, path, parent, {
		scope,
		assignment: automatic ? 'auto' : 'manual',
		shown: automatic,
		document_count: 0,
		contact_count: scope === 'contact' || scope === 'topic' ? 0 : null,
		document_type_count: scope === 'document_type' ? 0 : null,
		...extra
	});
}

const TAGS = [
	tag('t1', ['Insurance'], null, 'document', { document_count: 3 }),
	tag('t2', ['Insurance', 'Health'], 't1', 'document', { document_count: 2 }),
	tag('t3', ['Paid'], null, 'document', { assignment: 'manual', shown: false }),
	tag('g1', ['Insurer'], null, 'contact', { contact_count: 2, document_count: 5, shown: true }),
	tag('y1', ['Bills'], null, 'document_type', {
		document_type_count: 1,
		retention: keptFor(10)
	}),
	tag('p1', ['Work'], null, 'topic', { contact_count: 1, document_count: 4 })
];

beforeEach(() => {
	signIn('admin');
	testPage.url = new URL('http://lekto/ui/admin/master-data?tab=tags');
	vi.mocked(goto).mockReset();
	fetchMock = fakeApi({
		...masterData({
			'document-types': [
				documentTypeOf({ id: 'd1', name: 'Invoice', group_ids: ['y1'] }),
				documentTypeOf({ id: 'd2', name: 'Letter' })
			]
		}),
		// With the counts of their documents, or without them.
		'GET /api/v1/tags': (_, url) =>
			url.searchParams.get('document_counts') === 'true'
				? TAGS
				: problem(422, { detail: 'the panel asks for the counts' })
	});
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	session.clear();
	phone.override(null);
	masterDataDialogs.close();
});

const section = (title: string) => screen.getByRole('heading', { name: title }).closest('section')!;

describe('TagsPanel', () => {
	it('shows a section per kind with its tree, how tags are set and their usage as links', async () => {
		render(TagsPanel);
		expect(await screen.findByText('Health')).toBeTruthy();
		expect(screen.getAllByRole('heading').map((heading) => heading.textContent?.trim())).toEqual([
			m.master_document_tags(),
			m.master_contact_groups(),
			m.master_type_groups(),
			m.master_topics()
		]);
		// A child one level further in than its parent; no counts in the headers.
		const depth = (name: string) =>
			screen
				.getByText(name)
				.closest('li')!
				.querySelector('[data-depth]')!
				.getAttribute('data-depth');
		expect([depth('Insurance'), depth('Health'), depth('Paid')]).toEqual(['0', '1', '0']);
		expect(screen.getByText(m.tag_below({ count: 1 }))).toBeTruthy();
		const documents = within(section(m.master_document_tags()));
		// What differs from the default of the kind: set by hand, hidden; a group shown.
		expect(documents.getByText(m.tag_assignment_manual())).toBeTruthy();
		expect(documents.getByText(m.tag_hidden())).toBeTruthy();
		expect(within(section(m.master_type_groups())).queryByText(m.tag_hidden())).toBeNull();
		// A period its documents are kept for.
		expect(
			within(section(m.master_type_groups())).getByText(
				m.retention_badge({ period: m.rule_date_years({ count: '10' }) })
			)
		).toBeTruthy();
		const href = (scope: HTMLElement, name: string) =>
			within(scope).getByRole('link', { name }).getAttribute('href');
		expect(href(section(m.master_document_tags()), m.master_documents({ count: '3' }))).toBe(
			'/ui/documents?tag=t1'
		);
		const groups = section(m.master_contact_groups());
		expect(within(groups).getByText(m.tag_shown_badge())).toBeTruthy();
		expect(href(groups, m.master_contacts_many({ count: '2' }))).toBe(
			'/ui/admin/master-data?tab=contacts&group=g1'
		);
		// A group's documents are not its usage: its contacts are.
		expect(within(groups).queryByText(m.master_documents({ count: '5' }))).toBeNull();
		const types = section(m.master_type_groups());
		expect(href(types, m.master_types_one())).toBe(
			'/ui/admin/master-data?tab=document-types&group=y1'
		);
		expect(within(types).getByText('Invoice')).toBeTruthy();
		const topics = section(m.master_topics());
		expect(href(topics, m.master_contacts_one())).toBe(
			'/ui/admin/master-data?tab=contacts&topic=p1'
		);
		expect(href(topics, m.master_documents({ count: '4' }))).toBe('/ui/documents?topic=p1');
	});

	it('marks a closed tag and the tags below it, its documents still a link', async () => {
		const closedTags = [
			tag('s1', ['Steuer'], null, 'document', { document_count: 9 }),
			tag('s2', ['Steuer', 'Steuer 2025'], 's1', 'document', {
				document_count: 52,
				closed_at: '2026-11-30T10:00:00Z',
				closed: true
			}),
			tag('s3', ['Steuer', 'Steuer 2025', 'Belege'], 's2', 'document', {
				document_count: 4,
				closed: true
			})
		];
		fetchMock = fakeApi({ ...masterData(), 'GET /api/v1/tags': () => closedTags });
		vi.stubGlobal('fetch', fetchMock);
		render(TagsPanel);
		const row = async (name: string) => within((await screen.findByText(name)).closest('li')!);
		const year = await row('Steuer 2025');
		expect(year.getByText(m.tag_closed())).toBeTruthy();
		expect(
			year.getByText(m.tag_closed_since({ date: formatDate('2026-11-30T10:00:00Z') }))
		).toBeTruthy();
		expect(year.getByRole('link', { name: m.master_documents({ count: '52' }) })).toBeTruthy();
		// Below a closed tag it counts as closed, without a date of its own.
		const receipts = await row('Belege');
		expect(receipts.getByText(m.tag_closed())).toBeTruthy();
		expect((await row('Steuer')).queryByText(m.tag_closed())).toBeNull();
	});

	it('shows the kind the URL names and puts another choice there', async () => {
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=tags&kind=topics');
		render(TagsPanel);
		expect(await screen.findByText('Work')).toBeTruthy();
		expect(screen.getAllByRole('heading').map((heading) => heading.textContent?.trim())).toEqual([
			m.master_topics()
		]);
		// A bar of the kinds, each with how many tags it holds.
		const kinds = screen.getByRole('group', { name: m.tag_kinds_label() });
		const kind = (name: string) =>
			within(kinds).getByRole('button', { name: new RegExp(`^${name}`) });
		expect(kind(m.master_topics()).getAttribute('aria-pressed')).toBe('true');
		expect(
			within(kinds)
				.getAllByRole('button')
				.map((button) => button.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([
			`${m.tag_kinds_all()} 6`,
			`${m.master_document_tags()} 3`,
			`${m.master_contact_groups()} 1`,
			`${m.master_type_groups()} 1`,
			`${m.master_topics()} 1`
		]);
		await fireEvent.click(kind(m.master_contact_groups()));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=tags&kind=contact-groups', {
			reset: false
		});
		await fireEvent.click(kind(m.tag_kinds_all()));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=tags', { reset: false });
	});

	it('keeps a collapsed section collapsed in this browser', async () => {
		const first = render(TagsPanel);
		expect(await screen.findByText('Insurer')).toBeTruthy();
		await fireEvent.click(
			screen.getByRole('button', { name: m.tree_collapse({ name: m.master_contact_groups() }) })
		);
		expect(screen.queryByText('Insurer')).toBeNull();
		expect(JSON.parse(localStorage.getItem('lekto.master-data.tags.collapsed')!)).toEqual([
			'contact-groups'
		]);
		first.unmount();
		render(TagsPanel);
		expect(await screen.findByText('Health')).toBeTruthy();
		expect(screen.queryByText('Insurer')).toBeNull();
		await fireEvent.click(
			screen.getByRole('button', { name: m.tree_expand({ name: m.master_contact_groups() }) })
		);
		expect(screen.getByText('Insurer')).toBeTruthy();
		expect(localStorage.getItem('lekto.master-data.tags.collapsed')).toBeNull();
	});

	it('shows a kind the URL names open, though collapsed in this browser', async () => {
		localStorage.setItem('lekto.master-data.tags.collapsed', '["topics"]');
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=tags&kind=topics');
		render(TagsPanel);
		expect(await screen.findByText('Work')).toBeTruthy();
		// Nothing to collapse while it is the only one.
		expect(
			screen.queryByRole('button', { name: m.tree_expand({ name: m.master_topics() }) })
		).toBeNull();
		expect(localStorage.getItem('lekto.master-data.tags.collapsed')).toBe('["topics"]');
	});

	it('points to the list of a section only while it is open', async () => {
		render(TagsPanel);
		const collapse = await screen.findByRole('button', {
			name: m.tree_collapse({ name: m.master_contact_groups() })
		});
		const list = collapse.getAttribute('aria-controls');
		expect(list && document.getElementById(list)).toBeTruthy();
		await fireEvent.click(collapse);
		const expand = screen.getByRole('button', {
			name: m.tree_expand({ name: m.master_contact_groups() })
		});
		expect(expand.hasAttribute('aria-controls')).toBe(false);
	});

	it('collapses a tag with tags below it', async () => {
		render(TagsPanel);
		const collapse = await screen.findByRole('button', {
			name: m.tree_collapse({ name: 'Insurance' })
		});
		expect(collapse.getAttribute('aria-expanded')).toBe('true');
		await fireEvent.click(collapse);
		expect(screen.queryByText('Health')).toBeNull();
		expect(screen.getByText('Paid')).toBeTruthy();
		await fireEvent.click(
			screen.getByRole('button', { name: m.tree_expand({ name: 'Insurance' }) })
		);
		expect(screen.getByText('Health')).toBeTruthy();
	});

	it('finds tags by the name of a tag above them and shows only the sections with a match', async () => {
		render(TagsPanel, { query: 'insurance health' });
		expect(await screen.findByText('Health')).toBeTruthy();
		expect(screen.getByText('Insurance')).toBeTruthy(); // above the match
		expect(screen.queryByText('Paid')).toBeNull();
		expect(screen.getAllByRole('heading').map((heading) => heading.textContent?.trim())).toEqual([
			m.master_document_tags()
		]);
		// The counts are what the search finds, the tag above the match included.
		const kinds = screen.getByRole('group', { name: m.tag_kinds_label() });
		expect(
			within(kinds)
				.getAllByRole('button')
				.map((button) => button.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([
			`${m.tag_kinds_all()} 2`,
			`${m.master_document_tags()} 2`,
			`${m.master_contact_groups()} 0`,
			`${m.master_type_groups()} 0`,
			`${m.master_topics()} 0`
		]);
	});

	it('says that a search finds no tag', async () => {
		render(TagsPanel, { query: 'Niemand' });
		expect(await screen.findByText(m.assignment_none_found())).toBeTruthy();
	});

	it('finds a tag below a collapsed one, with nothing to collapse while it searches', async () => {
		const { rerender } = render(TagsPanel);
		await fireEvent.click(
			await screen.findByRole('button', { name: m.tree_collapse({ name: 'Insurance' }) })
		);
		await rerender({ query: 'health' });
		expect(screen.getByText('Health')).toBeTruthy();
		for (const name of [m.tree_collapse, m.tree_expand]) {
			expect(screen.queryByRole('button', { name: name({ name: 'Insurance' }) })).toBeNull();
		}
	});

	it('names at a type group the types of the groups below it, and says where none is', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData({
					'document-types': [documentTypeOf({ id: 'd1', name: 'Invoice', group_ids: ['y2'] })]
				}),
				'GET /api/v1/tags': () => [
					tag('y1', ['Bills'], null, 'document_type'),
					tag('y2', ['Bills', 'Utility'], 'y1', 'document_type')
				]
			})
		);
		render(TagsPanel);
		const row = (await screen.findByText('Bills')).closest('li')!;
		expect(within(row).getByText('Invoice')).toBeTruthy();
		expect(within(section(m.master_topics())).getByText(m.master_none())).toBeTruthy();
	});

	it('adds a tag of a section’s kind and opens a tag to edit', async () => {
		render(TagsPanel);
		await screen.findByText('Insurer');
		await fireEvent.click(screen.getByRole('button', { name: m.master_add_contact_group() }));
		expect(masterDataDialogs.request?.kind).toBe('contact-groups');
		await fireEvent.click(screen.getByRole('button', { name: m.master_edit({ name: 'Work' }) }));
		expect(masterDataDialogs.request).toMatchObject({ kind: 'topics', item: { id: 'p1' } });
	});

	it('takes a deleted tag out at once, before the list loads again', async () => {
		const user = userEvent.setup();
		fetchMock = fakeApi({
			...masterData(),
			'GET /api/v1/tags': () => TAGS,
			'GET /api/v1/users': () => [],
			'DELETE /api/v1/tags/t3': () => noContent()
		});
		vi.stubGlobal('fetch', fetchMock);
		render(WithDialogs, { component: TagsPanel });
		await user.click(await screen.findByRole('button', { name: m.master_edit({ name: 'Paid' }) }));
		await user.click(
			await screen.findByRole('button', { name: m.master_delete({ name: 'Paid' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		holdReads(fetchMock);
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(screen.queryByText('Paid')).toBeNull();
		expect(screen.getByText('Work')).toBeTruthy();
	});

	it('on a phone opens a tag with a tap on its row, short hints, the usage a number', async () => {
		phone.override(true);
		render(TagsPanel);
		const paid = await screen.findByText('Paid');
		expect(screen.queryByRole('button', { name: m.master_edit({ name: 'Paid' }) })).toBeNull();
		expect(screen.queryByRole('link')).toBeNull();
		expect(within(paid.closest('button')!).getByText(m.tag_manual_short())).toBeTruthy();
		const insurer = screen.getByText('Insurer').closest('button')!;
		expect(within(insurer).getByText('2')).toBeTruthy();
		expect(within(insurer).getByText(m.master_contacts_many({ count: '2' }))).toBeTruthy();
		await fireEvent.click(insurer);
		expect(masterDataDialogs.request).toMatchObject({ kind: 'contact-groups', item: { id: 'g1' } });
		// The section's description stays on wider screens.
		expect(screen.queryByText(m.tag_kind_contact_about())).toBeNull();
	});
});

describe('TagsPanel by the rights of the user', () => {
	// A contact group goes with the contacts, a type group with the document types, a topic and a
	// document tag with the tags.
	const SECTIONS = [
		{
			title: m.master_document_tags(),
			add: m.master_add_document_tag,
			tag: 'Insurance',
			kind: 'tags'
		},
		{
			title: m.master_contact_groups(),
			add: m.master_add_contact_group,
			tag: 'Insurer',
			kind: 'contacts'
		},
		{
			title: m.master_type_groups(),
			add: m.master_add_type_group,
			tag: 'Bills',
			kind: 'document_types'
		},
		{ title: m.master_topics(), add: m.master_add_topic, tag: 'Work', kind: 'tags' }
	] as const;

	async function shown(roles: Right[]) {
		session.clear();
		signIn('user', { roles });
		render(TagsPanel);
		await screen.findByText('Health');
	}

	it.each([
		['manage:tags_create', ['tags']],
		['manage:contacts_create', ['contacts']],
		['manage:document_types_create', ['document_types']],
		['manage:fields_create', []],
		['manage:tags', ['tags']]
	] as const)('offers to add with %s to the sections of %j', async (right, kinds) => {
		await shown([right]);
		for (const { title, add, kind } of SECTIONS) {
			expect(
				within(section(title)).queryByRole('button', { name: add() }) !== null,
				`${title} with ${right}`
			).toBe((kinds as readonly string[]).includes(kind));
		}
	});

	it.each([
		['manage:tags_create', []],
		['manage:tags', ['tags']],
		['manage:contacts', ['contacts']],
		['manage:document_types', ['document_types']],
		['manage:fields', []]
	] as const)(
		'lets who holds %s change the tags of %j and only view the others',
		async (right, kinds) => {
			await shown([right]);
			for (const { title, tag, kind } of SECTIONS) {
				const row = within(section(title));
				const changes = (kinds as readonly string[]).includes(kind);
				expect(
					row.queryByRole('button', { name: m.master_edit({ name: tag }) }) !== null,
					tag
				).toBe(changes);
				expect(
					row.queryByRole('button', { name: m.master_view({ name: tag }) }) !== null,
					tag
				).toBe(!changes);
			}
		}
	);
});
