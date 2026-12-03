import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { monthPeriod, NO_FILTERS, yearPeriod, type Filters } from '#lib/filters.ts';
import { formatDate, formatList } from '#lib/i18n.ts';
import type { Tag } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import ActiveFilters from './ActiveFilters.svelte';
import FilterPanel from './FilterPanel.svelte';
import PeriodFacet from './PeriodFacet.svelte';
import { lookupOf } from '#lib/testing/master-data.ts';
import { phone } from '#lib/phone.svelte.ts';
import { coarsePointer } from '#lib/touch.svelte.ts';

type Facets = components['schemas']['DocumentFacetsOut'];

function tag(
	id: string,
	path: string[],
	scope: string,
	color: string | null = null,
	parent: string | null = null
) {
	return {
		id,
		name: path[path.length - 1],
		path,
		scope,
		color,
		parent_id: parent,
		shown: true
	} as unknown as Tag;
}

const lookup = lookupOf({
	contacts: ['Nord', 'Süd', 'Ost', 'West', 'Mitte', 'Hafen', 'Bahn', 'Post'].map((name) => ({
		id: name.toLowerCase(),
		name,
		group_ids: name === 'Nord' ? ['g1'] : name === 'Süd' ? ['g1a'] : []
	})),
	documentTypes: [
		{ id: 'k1', name: 'Rechnung', group_ids: ['g2'] },
		{ id: 'k2', name: 'Brief', group_ids: [] }
	],
	tags: [
		tag('t1', ['Steuer'], 'document', 'amber'),
		tag('t2', ['Steuer', 'Lohn'], 'document', null, 't1'),
		tag('g1', ['Versorger'], 'contact', 'blue'),
		tag('g1a', ['Versorger', 'Wasser'], 'contact', null, 'g1'),
		tag('g2', ['Finanzen'], 'document_type'),
		tag('p1', ['Wohnung'], 'topic')
	],
	fields: [],
	spaces: [],
	users: []
});

const facets: Facets = {
	total: 12,
	contacts: [
		{ id: 'nord', count: 5 },
		{ id: 'süd', count: 3 },
		{ id: null, count: 2 },
		...['ost', 'west', 'mitte', 'hafen', 'bahn'].map((id) => ({ id, count: 1 }))
	],
	document_types: [{ id: 'k1', count: 9 }],
	contact_groups: [
		{ id: 'g1', count: 8 },
		{ id: 'g1a', count: 3 }
	],
	document_type_groups: [{ id: 'g2', count: 9 }],
	topics: [{ id: 'p1', count: 2 }],
	tags: [
		{ id: 't1', count: 4 },
		{ id: 't2', count: 1 }
	],
	years: [
		{ year: 2026, count: 8, months: [{ month: '2026-09', count: 8 }] },
		{ year: 2025, count: 2, months: [{ month: '2025-12', count: 2 }] }
	],
	undated: 2
};

function panel(
	filters: Filters = NO_FILTERS,
	showCounts = true,
	extra: {
		shown?: number | null;
		total?: number | null;
		footer?: boolean;
		facets?: Facets | null;
	} = {}
) {
	const onchange = vi.fn<(filters: Filters) => void>();
	render(FilterPanel, { filters, lookup, facets, showCounts, onchange, ...extra });
	return onchange;
}

/** The row of a kind, or the period, by its name. */
function row(title: string): HTMLElement {
	return screen.getByRole('group', { name: title });
}
/** The period's part of the bar (its months are a group of their own). */
const section = row;

/** Opens the dialog of a kind with the "›" of its row. */
async function dialog(user: ReturnType<typeof userEvent.setup>, title: string) {
	await user.click(screen.getByRole('button', { name: m.facet_open({ kind: title }) }));
	return screen.findByRole('dialog', { name: title });
}

/** The name of a month of 2026 (`index` from 0) as its bar says it, with its count. */
function monthName(index: number): RegExp {
	return new RegExp(`^${formatDate(new Date(2026, index, 1), { month: 'long', year: 'numeric' })}`);
}

function rows(within_: HTMLElement): string[] {
	return within(within_)
		.getAllByRole('checkbox')
		.map((row) => row.closest('label')?.textContent?.replace(/\s+/g, ' ').trim() ?? '');
}

describe('FilterPanel', () => {
	it('shows a row for each kind with what is chosen as chips that let it go', async () => {
		const user = userEvent.setup();
		const filters = { ...NO_FILTERS, contacts: ['nord'], contactGroups: ['g1'], topics: ['p1'] };
		const onchange = panel(filters);
		const contact = row(m.facet_contact());
		const group = within(contact).getByRole('button', {
			name: m.filter_group_remove({ name: 'Versorger' })
		});
		// The group first, as its chip: outlined in its colour.
		expect(group.closest('span')?.className).toContain('border-(--chip-fg)/45');
		expect(contact.textContent?.indexOf('Versorger')).toBeLessThan(
			contact.textContent!.indexOf('Nord')
		);
		await user.click(
			within(contact).getByRole('button', { name: m.filter_remove({ name: 'Nord' }) })
		);
		expect(onchange).toHaveBeenLastCalledWith({ ...filters, contacts: [] });
		expect(
			within(row(m.facet_topic())).getByRole('button', {
				name: m.filter_topic_remove({ name: 'Wohnung' })
			})
		).toBeTruthy();
		// Nothing chosen: all; the rest says what it holds.
		expect(row(m.facet_type()).textContent).toContain(m.facet_all());
		expect(row(m.facet_further()).textContent).toContain(m.facet_facts());
	});

	it('opens every contact in a dialog, most first, those without documents folded', async () => {
		const user = userEvent.setup();
		const onchange = panel();
		const contacts = await dialog(user, m.facet_contact());
		expect(within(contacts).getByText(m.filter_dialog_count({ count: '12' }))).toBeTruthy();
		const list = within(contacts).getByRole('group', { name: m.facet_contacts() });
		// Each with its initials (no logo), its groups and its count.
		expect(rows(list)).toEqual([
			'N Nord Versorger 5',
			'S Süd Wasser 3',
			'B Bahn 1',
			'H Hafen 1',
			'M Mitte 1',
			'O Ost 1',
			'W West 1'
		]);
		const folded = within(list).getByRole('button', {
			name: new RegExp(m.facet_more_contacts_one())
		});
		expect(folded.getAttribute('aria-expanded')).toBe('false');
		await user.click(folded);
		expect(rows(list)).toContain('P Post 0');
		await user.click(within(list).getByLabelText(/Süd/));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['süd'] });
	});

	it('finds a folded contact by its name', async () => {
		const user = userEvent.setup();
		panel();
		const contacts = await dialog(user, m.facet_contact());
		await user.type(within(contacts).getByLabelText(m.facet_search_contacts()), 'po');
		expect(rows(within(contacts).getByRole('group', { name: m.facet_contacts() }))).toEqual([
			'P Post 0'
		]);
	});

	it('shows the contact groups before the contacts, and narrows them to a chosen one', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, contactGroups: ['g1'] });
		const contacts = await dialog(user, m.facet_contact());
		const groups = within(contacts).getByRole('group', { name: m.facet_contact_groups() });
		const list = within(contacts).getByRole('group', {
			name: m.facet_contacts_in({ groups: 'Versorger' })
		});
		expect(groups.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
		expect(rows(list)).toEqual(['N Nord 5', 'S Süd 3']);
		const versorger = within(groups).getByRole('button', { name: /^Versorger/ });
		expect(versorger.getAttribute('aria-pressed')).toBe('true');
		expect(versorger.getAttribute('style')).toContain('--tag-blue-foreground');
		await user.click(within(contacts).getByRole('button', { name: m.filter_dialog_clear() }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: [], contactGroups: [] });
	});

	it('shows the types with their groups', async () => {
		const user = userEvent.setup();
		panel();
		const types = await dialog(user, m.facet_type());
		expect(rows(within(types).getByRole('group', { name: m.facet_types() }))).toEqual([
			'Rechnung Finanzen 9'
		]);
		expect(within(types).getByRole('button', { name: /^Finanzen/ })).toBeTruthy();
		// Nothing of it chosen: nothing to clear.
		expect(
			(within(types).getByRole('button', { name: m.filter_dialog_clear() }) as HTMLButtonElement)
				.disabled
		).toBe(true);
	});

	it('names the chosen groups as a list of which one must match (WF-16)', async () => {
		const user = userEvent.setup();
		panel({ ...NO_FILTERS, contactGroups: ['g1', 'g1a'] });
		const contacts = await dialog(user, m.facet_contact());
		const groups = formatList(['Versorger', 'Wasser'], 'disjunction');
		expect(
			within(contacts).getByRole('group', { name: m.facet_contacts_in({ groups }) })
		).toBeTruthy();
	});

	it('shows the types of a chosen group as the contacts, and clears both (WF-10)', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, typeGroups: ['g2'] });
		const types = await dialog(user, m.facet_type());
		const groups = within(types).getByRole('group', { name: m.facet_type_groups() });
		const list = within(types).getByRole('group', {
			name: m.facet_types_in({ groups: 'Finanzen' })
		});
		expect(groups.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
		expect(rows(list)).toEqual(['Rechnung 9']);
		await user.click(within(types).getByRole('button', { name: m.filter_dialog_clear() }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, types: [], typeGroups: [] });
	});

	it('folds the types without documents, and forgets the search of the contacts (WF-10)', async () => {
		const user = userEvent.setup();
		panel();
		const contacts = await dialog(user, m.facet_contact());
		await user.type(within(contacts).getByLabelText(m.facet_search_contacts()), 'po');
		await user.click(within(contacts).getByRole('button', { name: m.facet_done() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

		const types = await dialog(user, m.facet_type());
		const list = within(types).getByRole('group', { name: m.facet_types() });
		const folded = within(list).getByRole('button', {
			name: new RegExp(m.facet_more_types_one())
		});
		await user.click(folded);
		expect(rows(list)).toEqual(['Rechnung Finanzen 9', 'Brief 0']);
		await user.click(within(types).getByRole('button', { name: m.facet_done() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

		const again = await dialog(user, m.facet_contact());
		const search = within(again).getByLabelText(m.facet_search_contacts()) as HTMLInputElement;
		expect(search.value).toBe('');
		expect(rows(within(again).getByRole('group', { name: m.facet_contacts() }))).toHaveLength(7);
	});

	it('shows the tags as their chips in their colours, the path as tooltip', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, tags: ['t2'] });
		const tags = await dialog(user, m.facet_tags());
		const steuer = within(tags).getByRole('button', { name: /^Steuer/ });
		expect(steuer.getAttribute('style')).toContain('--tag-amber-foreground');
		expect(steuer.getAttribute('aria-pressed')).toBe('false');
		const lohn = within(tags).getByRole('button', { name: /^Lohn/ });
		expect(lohn.getAttribute('title')).toBe('Steuer › Lohn');
		expect(lohn.getAttribute('aria-pressed')).toBe('true');
		await user.click(steuer);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, tags: ['t2', 't1'] });
	});

	it('keeps a value without documents in its place, greyed', async () => {
		const user = userEvent.setup();
		panel(NO_FILTERS, true, { facets: { ...facets, tags: [{ id: 't1', count: 4 }] } });
		const tags = await dialog(user, m.facet_tags());
		const lohn = within(tags).getByRole('button', { name: /^Lohn/ }) as HTMLButtonElement;
		expect(lohn.disabled).toBe(true);
		expect(
			(within(tags).getByRole('button', { name: /^Steuer/ }) as HTMLButtonElement).disabled
		).toBe(false);
	});

	it('keeps every chip in its place while the dialog is open (WF-05)', async () => {
		const user = userEvent.setup();
		const many = lookupOf({
			tags: [
				tag('t1', ['Steuer'], 'document'),
				tag('t2', ['Lohn'], 'document'),
				tag('t3', ['Auto'], 'document')
			]
		});
		const counted = (...counts: [string, number][]) => ({
			...facets,
			tags: counts.map(([id, count]) => ({ id, count }))
		});
		const { rerender } = render(FilterPanel, {
			filters: NO_FILTERS,
			lookup: many,
			facets: counted(['t1', 9], ['t2', 5], ['t3', 2]),
			showCounts: true,
			onchange: vi.fn()
		});
		const tags = await dialog(user, m.facet_tags());
		const chips = () =>
			within(within(tags).getByRole('group', { name: m.facet_tags() })).getAllByRole('button');
		const names = () => chips().map((chip) => chip.textContent?.replace(/\s+/g, ' ').trim());
		expect(names()).toEqual(['Steuer 9', 'Lohn 5', 'Auto 2']);
		// "Auto" chosen: tags count with the whole filter, "Steuer" holds none now.
		await rerender({
			filters: { ...NO_FILTERS, tags: ['t3'] },
			facets: counted(['t3', 2], ['t2', 1])
		});
		expect(names()).toEqual(['Steuer 0', 'Lohn 1', 'Auto 2']);
		expect(chips().map((chip) => (chip as HTMLButtonElement).disabled)).toEqual([
			true,
			false,
			false
		]);
	});

	it('offers no closed tag, but keeps one chosen to take off', async () => {
		const user = userEvent.setup();
		const closedLookup = {
			...lookup,
			tags: lookup.tags.map((entry) => (entry.id === 't2' ? { ...entry, closed: true } : entry))
		};
		const render_ = (filters: Filters) =>
			render(FilterPanel, {
				filters,
				lookup: closedLookup,
				facets,
				showCounts: true,
				onchange: vi.fn()
			});
		const first = render_(NO_FILTERS);
		let tags = await dialog(user, m.facet_tags());
		expect(within(tags).queryByRole('button', { name: /^Lohn/ })).toBeNull();
		first.unmount();
		render_({ ...NO_FILTERS, tags: ['t2'] });
		tags = await dialog(user, m.facet_tags());
		const lohn = within(tags).getByRole('button', { name: /^Lohn/ });
		expect(lohn.getAttribute('aria-pressed')).toBe('true');
	});

	it('keeps a chosen value, and shows no counts and folds nothing while searching', async () => {
		const user = userEvent.setup();
		panel({ ...NO_FILTERS, contacts: ['post'] }, false);
		const contacts = await dialog(user, m.facet_contact());
		expect((within(contacts).getByLabelText(/Post/) as HTMLInputElement).checked).toBe(true);
		expect(within(contacts).queryByText('5')).toBeNull();
		expect(within(contacts).queryByText(m.filter_dialog_count({ count: '12' }))).toBeNull();
		expect(rows(within(contacts).getByRole('group', { name: m.facet_contacts() }))).toHaveLength(8);
	});

	it('shows how many of all documents the filters leave, and resets them', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, topics: ['p1'] }, true, { shown: 12, total: 30 });
		expect(screen.getByText(m.filters_shown_of({ shown: '12', total: '30' }))).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.filters_reset() }));
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('says no count at its foot while searching by words, as its dialog (WF-11)', () => {
		panel({ ...NO_FILTERS, topics: ['p1'] }, false, { shown: 12, total: 30 });
		expect(screen.queryByText(m.filters_shown_of({ shown: '12', total: '30' }))).toBeNull();
		expect(screen.queryByText(m.documents_total({ count: '12' }))).toBeNull();
		expect(screen.getByRole('button', { name: m.filters_reset() })).toBeTruthy();
	});

	it('cannot reset what is not filtered, and leaves its foot to the sheet on a phone', () => {
		const { unmount } = render(FilterPanel, {
			filters: NO_FILTERS,
			lookup,
			facets,
			showCounts: true,
			onchange: vi.fn()
		});
		expect(
			(screen.getByRole('button', { name: m.filters_reset() }) as HTMLButtonElement).disabled
		).toBe(true);
		unmount();
		panel(NO_FILTERS, true, { footer: false });
		expect(screen.queryByRole('button', { name: m.filters_reset() })).toBeNull();
	});

	it('suggests the most frequent values that narrow the choice, as filter toggles', async () => {
		const user = userEvent.setup();
		const onchange = panel();
		const often = screen.getByRole('group', { name: m.filter_suggestions() });
		const chips = within(often).getAllByRole('button');
		expect(chips.map((chip) => chip.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
			'Rechnung 9',
			'N Nord 5',
			'Steuer 4',
			'S Süd 3'
		]);
		expect(chips.every((chip) => chip.getAttribute('aria-pressed') === 'false')).toBe(true);
		await user.click(chips[1]);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['nord'] });
	});

	it('suggests no second value of a kind where one must match, nor while searching', () => {
		const { unmount } = render(FilterPanel, {
			filters: { ...NO_FILTERS, contacts: ['nord'], types: ['k1'] },
			lookup,
			facets,
			showCounts: true,
			onchange: vi.fn()
		});
		const often = screen.getByRole('group', { name: m.filter_suggestions() });
		expect(within(often).queryByRole('button', { name: /Süd/ })).toBeNull();
		expect(within(often).queryByRole('button', { name: /Rechnung/ })).toBeNull();
		unmount();
		panel(NO_FILTERS, false);
		expect(screen.queryByRole('group', { name: m.filter_suggestions() })).toBeNull();
	});

	it('chooses a year, a quick period, or a month of the chosen year', async () => {
		const user = userEvent.setup();
		const onchange = panel();
		const period = section(m.facet_period());
		await user.click(within(period).getByRole('button', { name: /^2026/ }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...yearPeriod(2026) });
		await user.click(within(period).getByRole('button', { name: m.facet_this_year() }));
		expect(onchange).toHaveBeenLastCalledWith({
			...NO_FILTERS,
			...yearPeriod(new Date().getFullYear()),
			period: 'this_year'
		});
		expect(within(period).getByText(m.facet_undated({ count: '2' }))).toBeTruthy();
		// No months until a year is chosen.
		expect(within(period).queryByRole('group', { name: /^Months|^Monate/ })).toBeNull();
	});

	it('chooses the years from one to another with a tap on a second year', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, ...yearPeriod(2025) });
		const period = section(m.facet_period());
		await user.click(within(period).getByRole('button', { name: /^2026/ }));
		const span = { dateFrom: yearPeriod(2025).dateFrom, dateTo: yearPeriod(2026).dateTo };
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...span, period: null });
	});

	it('names whole years as such, and lets them go', async () => {
		const user = userEvent.setup();
		const span = { dateFrom: yearPeriod(2025).dateFrom, dateTo: yearPeriod(2026).dateTo };
		const onchange = panel({ ...NO_FILTERS, ...span });
		const period = section(m.facet_period());
		for (const year of [/^2025/, /^2026/]) {
			expect(within(period).getByRole('button', { name: year }).getAttribute('aria-pressed')).toBe(
				'true'
			);
		}
		const name = m.period_span({ from: '2025', to: '2026' });
		await user.click(within(period).getByRole('button', { name: m.filter_remove({ name }) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, period: null });
	});

	it('shows the months of a chosen year, those without documents disabled', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, ...yearPeriod(2026) });
		const months = within(section(m.facet_period())).getByRole('group', {
			name: m.facet_months({ year: '2026' })
		});
		const october = within(months).getByRole('button', { name: monthName(9) });
		expect((october as HTMLButtonElement).disabled).toBe(true);
		await user.click(within(months).getByRole('button', { name: monthName(8) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...monthPeriod('2026-09') });
	});

	it('goes back to the year from a chosen month', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, ...monthPeriod('2026-09') });
		const months = within(section(m.facet_period())).getByRole('group', {
			name: m.facet_months({ year: '2026' })
		});
		const september = within(months).getByRole('button', { name: monthName(8) });
		expect(september.getAttribute('aria-pressed')).toBe('true');
		await user.click(september);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...yearPeriod(2026) });
	});

	it('lets a chosen year go', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, ...yearPeriod(2025) });
		const year = within(section(m.facet_period())).getByRole('button', { name: /^2025/ });
		expect(year.getAttribute('aria-pressed')).toBe('true');
		await user.click(year);
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});
});

describe('FilterSearch', () => {
	const field = () => screen.getByRole('combobox', { name: m.filter_search() });

	it('finds every kind of value by its letters, each in its form, the letters marked', async () => {
		const user = userEvent.setup();
		panel();
		await user.type(field(), 'st');
		const list = screen.getByRole('listbox', { name: m.filter_search_results() });
		const contacts = within(list).getByRole('group', { name: m.facet_contacts() });
		expect(
			within(contacts)
				.getAllByRole('option')
				.map((option) => option.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual(['O Ost 1', 'W West 1', 'P Post 0']);
		const tags = within(list).getByRole('group', { name: m.facet_tags() });
		const steuer = within(tags).getByRole('option');
		// The tag as its chip in its colour, the letters marked inside it.
		expect(steuer.querySelector('[style]')?.getAttribute('style')).toContain('--tag-amber');
		expect(steuer.querySelector('mark')?.textContent).toBe('St');
		// The rows step aside while words stand.
		expect(screen.queryByRole('group', { name: m.facet_contact() })).toBeNull();
	});

	it('takes the marked match with Enter, the arrows moving the mark', async () => {
		const user = userEvent.setup();
		const onchange = panel();
		await user.type(field(), 'o');
		const options = screen.getAllByRole('option');
		expect(options[0].getAttribute('aria-selected')).toBe('true');
		await user.keyboard('{ArrowDown}');
		expect(field().getAttribute('aria-activedescendant')).toBe(options[1].id);
		await user.keyboard('{Enter}');
		expect(onchange).toHaveBeenCalledTimes(1);
		expect((field() as HTMLInputElement).value).toBe('');
	});

	it('chooses a group, a year or lets a chosen value go', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, contacts: ['nord'] });
		await user.type(field(), 'versor{Enter}');
		expect(onchange).toHaveBeenLastCalledWith({
			...NO_FILTERS,
			contacts: ['nord'],
			contactGroups: ['g1']
		});
		await user.type(field(), '2025{Enter}');
		expect(onchange).toHaveBeenLastCalledWith({
			...NO_FILTERS,
			contacts: ['nord'],
			...yearPeriod(2025),
			period: null
		});
		await user.type(field(), 'nord');
		// Chosen: a check mark to see, a word to hear (no label on an svg without a role; WF-19).
		const nord = screen.getByRole('option', { name: new RegExp(m.filter_search_chosen()) });
		expect(nord.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true');
		expect(nord.querySelector('svg[aria-label]')).toBeNull();
		await user.keyboard('{Enter}');
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('takes another field without the period of the one before (WF-01)', async () => {
		const user = userEvent.setup();
		const fields = lookupOf({
			fields: [
				{ id: 'f1', name: 'Bezugszeitraum', data_type: 'period' },
				{ id: 'f2', name: 'Zähler', data_type: 'text' }
			]
		}).fields;
		const onchange = vi.fn<(filters: Filters) => void>();
		const filters = { ...NO_FILTERS, field: 'f1', fieldFrom: '2026-07-01', fieldTo: '2026-09-30' };
		render(FilterPanel, {
			filters,
			lookup: { ...lookup, fields },
			facets,
			showCounts: true,
			onchange
		});
		// The API refuses a period for a field without dates.
		await user.type(field(), 'zähler{Enter}');
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, field: 'f2' });
		// The chosen field taken again lets it go, with its period.
		await user.type(field(), 'bezugs{Enter}');
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('finds every word in any order, and marks each as it is written (WF-06)', async () => {
		const user = userEvent.setup();
		render(FilterPanel, {
			filters: NO_FILTERS,
			lookup: lookupOf({
				contacts: [
					{ id: 'c1', name: 'Muster Bäckerei', group_ids: [] },
					{ id: 'c2', name: 'İstanbul Muster', group_ids: [] }
				]
			}),
			facets,
			showCounts: true,
			onchange: vi.fn()
		});
		// As every other search of the browser, the dialog of the same bar too.
		await user.type(field(), 'bäckerei muster');
		const options = screen.getAllByRole('option');
		expect(options).toHaveLength(1);
		const marks = (option: HTMLElement) =>
			[...option.querySelectorAll('mark')].map((mark) => mark.textContent?.trim());
		expect(marks(options[0])).toEqual(['Muster', 'Bäckerei']);
		await user.clear(field());
		await user.type(field(), 'stanbul');
		expect(marks(screen.getByRole('option'))).toEqual(['stanbul']);
	});

	it('keeps the focus in its field after a match, but not under a finger (WF-19)', async () => {
		const user = userEvent.setup();
		panel();
		await user.type(field(), 'nord');
		await user.click(screen.getByRole('option', { name: /Nord/ }));
		expect(document.activeElement).toBe(field());
		coarsePointer.override(true);
		try {
			await user.type(field(), 'süd');
			await user.click(screen.getByRole('option', { name: /Süd/ }));
			// The keyboard of the screen stays down over what the tap changed.
			expect(document.activeElement).not.toBe(field());
		} finally {
			coarsePointer.override(null);
		}
	});

	it('says when nothing matches, and Escape lets the words go', async () => {
		const user = userEvent.setup();
		panel();
		await user.type(field(), 'xyz');
		// Said as it comes, outside the list of options (WF-19).
		const none = screen.getByText(m.filter_search_none({ words: 'xyz' }));
		expect(none.closest('[role="status"]')).not.toBeNull();
		expect(none.closest('[role="listbox"]')).toBeNull();
		await user.keyboard('{Escape}');
		expect((field() as HTMLInputElement).value).toBe('');
		expect(screen.getByRole('group', { name: m.facet_contact() })).toBeTruthy();
	});

	it('takes the focus with the key F, not while one types', async () => {
		const user = userEvent.setup();
		panel();
		(document.activeElement as HTMLElement | null)?.blur();
		await user.keyboard('f');
		expect(document.activeElement).toBe(field());
		expect((field() as HTMLInputElement).value).toBe('');
		await user.keyboard('f');
		expect((field() as HTMLInputElement).value).toBe('f');
	});

	it('leaves the key F to an open dialog and its lists (WF-02)', async () => {
		const user = userEvent.setup();
		panel();
		const more = await dialog(user, m.facet_further());
		const done = within(more).getByRole('button', { name: m.facet_done() });
		done.focus();
		await user.keyboard('f');
		// Not into the search behind the dialog.
		expect(document.activeElement).toBe(done);
	});

	it('takes no keydown without a key for its own (WF-02)', () => {
		panel();
		const errors: unknown[] = [];
		const hear = (event: ErrorEvent) => {
			errors.push(event.error);
			event.preventDefault();
		};
		window.addEventListener('error', hear);
		// A browser's autofill sends one.
		window.dispatchEvent(new Event('keydown'));
		window.removeEventListener('error', hear);
		expect(errors).toEqual([]);
	});
});

describe('PeriodFacet', () => {
	const years = [{ year: new Date().getFullYear() - 1, count: 3, months: [] }];
	const last = new Date().getFullYear() - 1;
	const span = (count: number) =>
		Array.from({ length: count }, (_, index) => ({
			year: new Date().getFullYear() - index,
			count: index + 1,
			months: []
		}));
	const NO_PERIOD = { dateFrom: null, dateTo: null, period: null };

	it("takes the period of a date or period field's value, not of another field", async () => {
		const user = userEvent.setup();
		const fields = lookupOf({
			fields: [
				{ id: 'f1', name: 'Bezugszeitraum', data_type: 'period' },
				{ id: 'f2', name: 'Zähler', data_type: 'text' }
			]
		}).fields;
		const onchange = vi.fn<(filters: Filters) => void>();
		const filters = { ...NO_FILTERS, field: 'f1' };
		const { rerender } = render(FilterPanel, {
			filters,
			lookup: { ...lookup, fields },
			facets,
			showCounts: true,
			onchange
		});
		const more = await dialog(user, m.facet_further());
		const values = within(more).getByRole('group', {
			name: m.filter_field_values({ name: 'Bezugszeitraum' })
		});
		const written = within(values).getByLabelText(m.field_period_notation());
		await user.type(written, '2026-Q3{Enter}');
		expect(onchange).toHaveBeenLastCalledWith({
			...filters,
			fieldFrom: '2026-07-01',
			fieldTo: '2026-09-30'
		});
		// Another field lets the period go; a field of text has none.
		await rerender({ filters: { ...NO_FILTERS, field: 'f2' } });
		expect(
			within(more).queryByRole('group', { name: m.filter_field_values({ name: 'Zähler' }) })
		).toBeNull();
	});

	it('tells a quick pick from the bar of the same days (WG-03)', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn();
		const props = { years, undated: 0, showCounts: true, onchange };
		// The quick pick: the chip is pressed, the bar of that year is not.
		const { unmount } = render(PeriodFacet, {
			...props,
			period: { ...yearPeriod(last), period: 'last_year' as const }
		});
		const chip = () => screen.getByRole('button', { name: m.facet_last_year() });
		const bar = () => screen.getByRole('button', { name: new RegExp(`^${last}`) });
		expect(chip().getAttribute('aria-pressed')).toBe('true');
		expect(bar().getAttribute('aria-pressed')).toBe('false');
		await user.click(bar());
		expect(onchange).toHaveBeenLastCalledWith({ ...yearPeriod(last), period: null });
		unmount();
		// The bar: the other way round.
		render(PeriodFacet, { ...props, period: { ...yearPeriod(last), period: null } });
		expect(chip().getAttribute('aria-pressed')).toBe('false');
		expect(bar().getAttribute('aria-pressed')).toBe('true');
		await user.click(chip());
		expect(onchange).toHaveBeenLastCalledWith({ ...yearPeriod(last), period: 'last_year' });
	});

	it('stands every year from the oldest to this one in view, one stop for the keyboard', async () => {
		const user = userEvent.setup();
		render(PeriodFacet, {
			years: span(12).filter((_, index) => index !== 3),
			undated: 0,
			period: NO_PERIOD,
			showCounts: true,
			onchange: vi.fn()
		});
		const bars = within(screen.getByRole('group', { name: m.facet_years() })).getAllByRole(
			'button'
		);
		// The year without documents stands too.
		expect(bars).toHaveLength(12);
		const now = new Date().getFullYear();
		expect(bars.filter((bar) => bar.tabIndex === 0).map((bar) => bar.dataset.year)).toEqual([
			String(now)
		]);
		bars[11].focus();
		await user.keyboard('{ArrowLeft}');
		expect(document.activeElement).toBe(bars[10]);
		await user.keyboard('{Home}');
		expect(document.activeElement).toBe(bars[0]);
	});

	it('stands with documents of this year alone, the year named once', () => {
		const now = new Date().getFullYear();
		const props = {
			years: span(1),
			undated: 0,
			period: NO_PERIOD,
			showCounts: true,
			onchange: vi.fn()
		};
		for (const onPhone of [false, true]) {
			phone.override(onPhone);
			try {
				const { unmount } = render(PeriodFacet, props);
				expect(screen.getAllByText(String(now))).toHaveLength(1);
				unmount();
			} finally {
				phone.override(null);
			}
		}
	});

	it('chooses the years with two handles on a phone, every year at both ends', async () => {
		const user = userEvent.setup();
		phone.override(true);
		try {
			const onchange = vi.fn();
			render(PeriodFacet, {
				years: span(5),
				undated: 0,
				period: NO_PERIOD,
				showCounts: true,
				onchange
			});
			const now = new Date().getFullYear();
			const from = screen.getByRole('slider', { name: m.facet_period_from() });
			const to = screen.getByRole('slider', { name: m.facet_period_to() });
			expect([from.getAttribute('aria-valuenow'), to.getAttribute('aria-valuenow')]).toEqual([
				String(now - 4),
				String(now)
			]);
			from.focus();
			await user.keyboard('{ArrowRight}');
			expect(onchange).toHaveBeenLastCalledWith({
				dateFrom: yearPeriod(now - 3).dateFrom,
				dateTo: yearPeriod(now).dateTo,
				period: null
			});
			// No bar to tap: a finger's handles choose.
			expect(
				screen.queryByRole('group', { name: m.facet_years() })?.querySelector('button[data-year]')
			).toBeFalsy();
		} finally {
			phone.override(null);
		}
	});
});

describe('ActiveFilters', () => {
	it('shows each chosen value as a chip that lets it go, and a reset', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn<(filters: Filters) => void>();
		const filters = {
			...NO_FILTERS,
			contacts: ['nord'],
			topics: ['p1'],
			...monthPeriod('2026-09')
		};
		render(ActiveFilters, { filters, lookup, onchange });
		await user.click(screen.getByRole('button', { name: m.filter_remove({ name: 'Nord' }) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...filters, contacts: [] });
		const topic = screen.getByRole('button', { name: m.filter_topic_remove({ name: 'Wohnung' }) });
		// A pill like every chip (web/DESIGN.md), the topic with an edge.
		expect(topic.closest('span')?.className).toContain('rounded-full');
		expect(topic.closest('span')?.className).toMatch(/(^| )border( |$)/);
		expect(screen.getByText(/September 2026/)).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.filter_reset() }));
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('draws a contact with its initials and a type with its icon, as the bar does (WF-12)', () => {
		const filters = { ...NO_FILTERS, contacts: ['nord'], types: ['k1'] };
		const icons = {
			...lookup,
			documentTypes: lookup.documentTypes.map((type) => ({ ...type, icon: 'receipt' }))
		};
		render(ActiveFilters, { filters, lookup: icons, onchange: vi.fn() });
		const contact = screen.getByRole('button', { name: m.filter_remove({ name: 'Nord' }) });
		const type = screen.getByRole('button', { name: m.filter_remove({ name: 'Rechnung' }) });
		const above = [contact, type].map((remove) => remove.parentElement as HTMLElement);
		expect(above[0].querySelector('[data-initials]')?.textContent?.trim()).toBe('N');
		expect(above[1].querySelector('svg')).not.toBeNull();
		cleanup();

		// The same chips in the rows of the filter bar, as large on a phone.
		phone.override(true);
		try {
			panel(filters, true, { facets });
			const nord = within(row(m.facet_contact())).getByRole('button', {
				name: m.filter_remove({ name: 'Nord' })
			}).parentElement as HTMLElement;
			expect(nord.outerHTML).toBe(above[0].outerHTML);
		} finally {
			phone.override(null);
		}
	});

	it('names the field and the period of its value, and lets both go', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn<(filters: Filters) => void>();
		const fields = lookupOf({
			fields: [{ id: 'f1', name: 'Bezugszeitraum', data_type: 'period' }]
		}).fields;
		const filters = { ...NO_FILTERS, field: 'f1', fieldFrom: '2026-09-01', fieldTo: '2026-09-30' };
		render(ActiveFilters, { filters, lookup: { ...lookup, fields }, onchange });
		const name = `Bezugszeitraum: ${formatDate('2026-09-01', { month: 'long', year: 'numeric' })}`;
		await user.click(screen.getByRole('button', { name: m.filter_remove({ name }) }));
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('shows tags, topics and groups as their chips, in their colours', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn<(filters: Filters) => void>();
		const filters = { ...NO_FILTERS, tags: ['t1'], contactGroups: ['g1'] };
		render(ActiveFilters, { filters, lookup, onchange });
		const remove = screen.getByRole('button', { name: m.filter_tag_remove({ name: 'Steuer' }) });
		expect(remove.closest('span')?.getAttribute('style')).toContain('--tag-amber-foreground');
		const group = screen.getByRole('button', {
			name: m.filter_group_remove({ name: 'Versorger' })
		});
		expect(group.closest('span')?.className).toContain('border-(--chip-fg)/45');
		await user.click(remove);
		expect(onchange).toHaveBeenLastCalledWith({ ...filters, tags: [] });
	});

	it('shows only the chip of a selection beside the filter bar', () => {
		const filters = { ...NO_FILTERS, contacts: ['nord'] };
		render(ActiveFilters, { filters, lookup, onchange: vi.fn(), selection: 2, values: false });
		expect(screen.getByText(m.selection_chip({ count: '2' }))).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.filter_remove({ name: 'Nord' }) })).toBeNull();
		expect(screen.queryByRole('button', { name: m.filter_reset() })).toBeNull();
	});

	it('shows nothing while nothing is chosen, and no lane', () => {
		const { container } = render(ActiveFilters, { filters: NO_FILTERS, lookup, onchange: vi.fn() });
		expect(container.textContent?.trim()).toBe('');
		for (const label of [m.lane_green(), m.lane_yellow(), m.lane_red(), m.lane_running()]) {
			expect(screen.queryByRole('button', { name: label })).toBeNull();
		}
	});
});
