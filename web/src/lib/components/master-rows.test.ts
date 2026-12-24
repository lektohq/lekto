import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { desktop } from '#lib/desktop.svelte.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, masterData, problem, type Routes, calls } from '#lib/testing/api.ts';
import { contactOf, documentTypeOf, fieldOf, tagOf } from '#lib/testing/master-data.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import FieldsPanel from './FieldsPanel.svelte';
import MasterDataList from './MasterDataList.svelte';
import ProposalsPanel from './ProposalsPanel.svelte';
import TagsPanel from './TagsPanel.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

// The rows of the contacts, the types and the fields are built alike (web/DESIGN.md, "Master
// data tabs"): what stands in one at each width and in which order, and the widths of the
// columns, each list its own. And the tabs load alike.
const TYPES = [
	documentTypeOf({ id: 't1', name: 'Rechnung', description: 'Eine Forderung', group_ids: ['g1'] }),
	documentTypeOf({ id: 't2', name: 'Mahnung' }),
	documentTypeOf({ id: 't3', name: 'Vertrag' })
];
const data = () =>
	masterData({
		contacts: [
			contactOf({
				id: 'c1',
				name: 'Nord Muster',
				aliases: ['NM'],
				topic_ids: ['p1'],
				group_ids: ['c-a', 'c-b', 'c-c']
			}),
			contactOf({ id: 'c2', name: 'Stadtwerke' })
		],
		'document-types': TYPES,
		tags: [
			tagOf({ id: 'g1', name: 'Geld', scope: 'document_type' }),
			tagOf({ id: 'c-a', name: 'Bank', scope: 'contact' }),
			tagOf({ id: 'c-b', name: 'Haus', scope: 'contact' }),
			tagOf({ id: 'c-c', name: 'Verein', scope: 'contact' })
		],
		fields: [
			fieldOf({
				id: 'f1',
				name: 'Nummer',
				description: 'Unter der sie läuft',
				position: 5,
				document_type_ids: ['t1', 't2', 't3'],
				required_document_type_ids: ['t3']
			}),
			fieldOf({ id: 'f2', name: 'Frei', document_type_ids: [] })
		]
	});

let fetchMock: ReturnType<typeof fakeApi>;
function serve(more: Routes = {}) {
	fetchMock = fakeApi({ ...data(), 'GET /api/v1/proposals': () => [], ...more });
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	testPage.url = new URL('http://lekto/ui/admin/master-data');
	signIn('admin', { id: 'admin', username: 'admin' });
	serve();
});

afterEach(() => {
	phone.override(null);
	desktop.override(null);
	masterDataDialogs.close();
	scope.set(false);
	session.clear();
	localStorage.clear();
});

/** What `node` says; between the facts of a line the dot, the comma for a screen reader aside. */
const said = (node: Element) =>
	(node.textContent ?? '')
		.replace(/\s+/g, ' ')
		.replace(/ ?, ?· ?/g, ' · ')
		.trim();
const optional = (name: string) => `${name} (${m.field_def_optional_short()})`;
const more = (count: number) => m.master_groups_more({ count });

/** The row of `name`: the texts of its parts in their order, and the widths of its columns. */
async function row(name: string) {
	const item = (await screen.findByText(name)).closest('li')!;
	// Between what leads the row and its usage.
	const content = item.querySelector('.flex-1.flex-col')!;
	const texts = [...content.querySelectorAll('.line-clamp-2, .truncate, .rounded-full, .text-xs')]
		.filter((node) => said(node) !== '' && !node.parentElement!.closest('.rounded-full'))
		.map(said);
	const widths = [...content.querySelectorAll('span')].flatMap((node) =>
		[...node.classList].filter((name) => /^w-\d+$/.test(name))
	);
	return { item, texts, widths };
}

const LISTS = [
	{
		name: 'a contact',
		list: MasterDataList,
		props: { kind: 'contacts' },
		kind: 'contacts',
		row: 'Nord Muster',
		about: m.master_alias_short({ alias: 'NM' }),
		chips: ['Bank', 'Haus', 'Verein'],
		facts: m.master_topic_one(),
		rest: 'Verein',
		widths: ['w-50', 'w-60']
	},
	{
		name: 'a type',
		list: MasterDataList,
		props: { kind: 'document-types' },
		kind: 'document-types',
		row: 'Rechnung',
		about: 'Eine Forderung',
		chips: ['Geld'],
		facts: m.master_field_one(),
		rest: null,
		widths: ['w-50', 'w-60']
	},
	{
		name: 'a field',
		list: FieldsPanel,
		props: {},
		kind: 'fields',
		row: 'Nummer',
		about: 'Unter der sie läuft',
		chips: [optional('Mahnung'), optional('Rechnung'), `Vertrag (${m.field_def_required_short()})`],
		facts: m.field_def_position_short({ position: '5' }),
		rest: m.field_def_required_in({ scope: 'Vertrag' }),
		widths: ['w-72', 'w-44']
	}
];

/** The first `room` of `chips`, then how many more. */
const cut = (chips: string[], room: number) => [
	...chips.slice(0, room),
	...(chips.length > room ? [more(chips.length - room)] : [])
];

describe('the row of', () => {
	it.each(LISTS)('$name on a phone: one chip, then what it is', async (each) => {
		phone.override(true);
		render(each.list as never, each.props as never);
		const { texts, item } = await row(each.row);
		expect(texts).toEqual([each.row, ...cut(each.chips, 1), each.about]);
		// What else it holds is in its editor.
		expect(said(item)).not.toContain(each.facts);
	});

	it.each(LISTS)('$name on a phone: a tap opens it, no button of its own', async (each) => {
		phone.override(true);
		render(each.list as never, each.props as never);
		const { item } = await row(each.row);
		expect(within(item).getAllByRole('button')).toHaveLength(1);
		expect(within(item).queryByRole('link')).toBeNull();
		await userEvent.click(within(item).getByRole('button'));
		expect(masterDataDialogs.request).toMatchObject({ kind: each.kind, item: { name: each.row } });
	});

	it.each(LISTS)('$name wider: two chips, then what it is and holds, in one line', async (each) => {
		phone.override(false);
		desktop.override(false);
		render(each.list as never, each.props as never);
		const { texts, item } = await row(each.row);
		expect(texts).toEqual([each.row, ...cut(each.chips, 2), `${each.about} · ${each.facts}`]);
		expect(item.className).toContain('min-h-17 lg:min-h-16');
	});

	it.each(LISTS)('$name on a desktop: its chips and what it holds in columns', async (each) => {
		desktop.override(true);
		render(each.list as never, each.props as never);
		const { texts, widths, item } = await row(each.row);
		expect(texts).toEqual([each.row, each.about, ...cut(each.chips, 2), each.facts]);
		expect(widths).toEqual(each.widths);
		if (each.rest) {
			const others = within(item).getByText(more(each.chips.length - 2));
			expect(await tooltipOf(userEvent.setup(), others)).toBe(each.rest);
		}
	});

	it('an item with nothing but its name: that alone, its columns empty', async () => {
		desktop.override(true);
		render(MasterDataList, { kind: 'contacts' });
		const { texts, widths } = await row('Stadtwerke');
		expect(texts).toEqual(['Stadtwerke']);
		expect(widths).toEqual(['w-50', 'w-60']);
	});

	it('a field of no type yet: on a desktop in words, narrower nothing', async () => {
		desktop.override(true);
		const { unmount } = render(FieldsPanel);
		expect((await row('Frei')).texts).toEqual(['Frei', m.field_def_no_type()]);
		unmount();
		desktop.override(false);
		phone.override(true);
		render(FieldsPanel);
		expect((await row('Frei')).texts).toEqual(['Frei']);
	});
});

describe('the pages of', () => {
	const many = Array.from({ length: 30 }, (_, index) => ({
		id: `x${index}`,
		name: `Muster ${String(index + 1).padStart(2, '0')}`
	}));

	it.each([
		{
			name: 'the contacts',
			list: MasterDataList,
			props: { kind: 'contacts' },
			given: { contacts: many.map(contactOf) }
		},
		{
			name: 'the types',
			list: MasterDataList,
			props: { kind: 'document-types' },
			given: { 'document-types': many.map(documentTypeOf) }
		},
		{ name: 'the fields', list: FieldsPanel, props: {}, given: { fields: many.map(fieldOf) } }
	])('$name hold 25 each', async ({ list, props, given }) => {
		serve(masterData(given));
		render(list as never, props as never);
		expect(await screen.findByText('Muster 25')).toBeTruthy();
		expect(screen.queryByText('Muster 26')).toBeNull();
		expect(screen.getByText(m.pagination_range({ from: '1', to: '25', total: '30' }))).toBeTruthy();
	});
});

describe('the load of', () => {
	const TABS = [
		{ name: 'the contacts', tab: MasterDataList, props: { kind: 'contacts' }, path: 'contacts' },
		{ name: 'the fields', tab: FieldsPanel, props: {}, path: 'fields' },
		{ name: 'the tags', tab: TagsPanel, props: {}, path: 'tags' },
		{ name: 'the proposals', tab: ProposalsPanel, props: {}, path: 'proposals' }
	];
	const asked = (path: string) =>
		calls(fetchMock).filter((call) => call.split('?')[0] === `GET /api/v1/${path}`);

	it.each(TABS)('$name: again after a dialog saved', async ({ tab, props, path }) => {
		render(tab as never, props as never);
		await waitFor(() => expect(asked(path)).toHaveLength(1));
		masterDataDialogs.saved();
		await waitFor(() => expect(asked(path)).toHaveLength(2));
	});

	it.each(TABS.slice(0, 3))('$name: again for all users', async ({ tab, props, path }) => {
		render(tab as never, props as never);
		await waitFor(() => expect(asked(path)).toHaveLength(1));
		scope.set(true);
		await waitFor(() => expect(asked(path)).toHaveLength(2));
		expect(asked(path)[1]).toContain('all_users=true');
	});

	it.each(TABS)('$name: says what went wrong and tries again', async ({ tab, props, path }) => {
		let fails = true;
		const route = `GET /api/v1/${path}`;
		const lists: Routes = { ...data(), 'GET /api/v1/proposals': () => [] };
		serve({ [route]: (...asked) => (fails ? problem(500) : lists[route](...asked)) });
		render(tab as never, props as never);
		const alert = await screen.findByRole('alert');
		fails = false;
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
	});
});
