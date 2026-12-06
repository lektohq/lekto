import { render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { NO_FILTERS, type Filters } from '#lib/filters.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import { dialog, facets, lookup, panel, row, rows, tag } from '#lib/testing/filter-bar.ts';
import FilterPanel from './FilterPanel.svelte';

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
		expect(lohn.hasAttribute('title')).toBe(false);
		expect(await tooltipOf(user, lohn)).toBe('Steuer › Lohn');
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

	it('puts the contacts chosen first when their dialog opens, and moves none while it is open', async () => {
		const user = userEvent.setup();
		const props = { lookup, facets, showCounts: true, onchange: vi.fn() };
		const { rerender } = render(FilterPanel, { ...props, filters: NO_FILTERS });
		let contacts = await dialog(user, m.facet_contact());
		const list = () => within(contacts).getByRole('group', { name: m.facet_contacts() });
		const before = rows(list());
		expect(before.slice(0, 3)).toEqual(['N Nord Versorger 5', 'S Süd Wasser 3', 'B Bahn 1']);
		await rerender({ ...props, filters: { ...NO_FILTERS, contacts: ['mitte', 'süd'] } });
		expect(rows(list())).toEqual(before);
		await user.click(within(contacts).getByRole('button', { name: m.facet_done() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		contacts = await dialog(user, m.facet_contact());
		expect(rows(list())).toEqual([
			'S Süd Wasser 3',
			'M Mitte 1',
			'N Nord Versorger 5',
			'B Bahn 1',
			'H Hafen 1',
			'O Ost 1',
			'W West 1'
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
});
