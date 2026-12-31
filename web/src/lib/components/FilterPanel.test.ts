import { screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import { NO_FILTERS, type Filters } from '#lib/filters.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { TREE_LIMITS } from '#lib/rules/tree.ts';
import { lookupOf, spaceOf } from '#lib/testing/master-data.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import { knowConditions, sealedAs } from '#lib/testing/refs.ts';
import { fakeApi, problem, held, offline, type Route } from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import {
	BETRAG,
	dialog,
	FAELLIG,
	facets,
	followed,
	lookup,
	panel,
	row,
	rows,
	sealing,
	withCounter,
	withFields,
	ZAEHLER,
	completeCondition
} from '#lib/testing/filter-bar.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import { settled } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';

describe('FilterPanel', () => {
	it('shows a row for each kind with what is chosen as chips that let it go', async () => {
		const user = userEvent.setup();
		const filters = { ...NO_FILTERS, contacts: ['nord'], contactGroups: ['g1'], topics: ['p1'] };
		const { onchange } = panel(filters);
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
		// Nothing chosen: all; the conditions say what they look at.
		expect(row(m.facet_type()).textContent).toContain(m.facet_all());
		expect(row(m.facet_status()).textContent).toContain(m.facet_all());
		expect(row(m.facet_conditions()).textContent).toContain(m.filter_conditions_hint());
	});

	it('has a row for the space only where there are several', async () => {
		const home = spaceOf({ id: 's1', name: 'Haushalt' });
		const club = spaceOf({ id: 's2', name: 'Musterverein' });
		const { rerender } = panel(NO_FILTERS, true, { lookup: { ...lookup, spaces: [home] } });
		const space = () => screen.queryByRole('group', { name: m.field_space() });
		expect(space()).toBeNull();
		await rerender({ lookup: { ...lookup, spaces: [home, club] } });
		expect(space()).not.toBeNull();
	});

	it('opens every contact in a dialog, most first, those without documents folded', async () => {
		const user = userEvent.setup();
		const { onchange } = panel();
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
		await user.click(within(list).getByRole('checkbox', { name: /Süd/ }));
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
		const { onchange } = panel({ ...NO_FILTERS, contactGroups: ['g1'] });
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

	it('names the chosen groups as a list of which one must match', async () => {
		const user = userEvent.setup();
		panel({ ...NO_FILTERS, contactGroups: ['g1', 'g1a'] });
		const contacts = await dialog(user, m.facet_contact());
		const groups = formatList(['Versorger', 'Wasser'], 'disjunction');
		expect(
			within(contacts).getByRole('group', { name: m.facet_contacts_in({ groups }) })
		).toBeTruthy();
	});

	it('shows the types of a chosen group as the contacts, and clears both', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, typeGroups: ['g2'] });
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

	it('folds the types without documents', async () => {
		const user = userEvent.setup();
		panel();
		const types = await dialog(user, m.facet_type());
		const list = within(types).getByRole('group', { name: m.facet_types() });
		const folded = within(list).getByRole('button', {
			name: new RegExp(m.facet_more_types_one())
		});
		await user.click(folded);
		expect(rows(list)).toEqual(['Rechnung Finanzen 9', 'Brief 0']);
	});

	it('shows the tags as their chips in their colours, the path as tooltip', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, tags: ['t2'] });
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
		const { rerender } = panel(NO_FILTERS, true, {
			facets: { ...facets, tags: [{ id: 't1', count: 4 }] }
		});
		const tags = await dialog(user, m.facet_tags());
		const lohn = within(tags).getByRole('button', { name: /^Lohn/ }) as HTMLButtonElement;
		expect(lohn.disabled).toBe(true);
		expect(
			(within(tags).getByRole('button', { name: /^Steuer/ }) as HTMLButtonElement).disabled
		).toBe(false);
		// Chosen or left out, it stays to let go of.
		for (const filters of [{ tags: ['t2'] }, { notTags: ['t2'] }]) {
			await rerender({ filters: { ...NO_FILTERS, ...filters } });
			expect(isOff(within(tags).getByRole('button', { name: /Lohn/ }))).toBe(false);
		}
	});

	it('keeps every chip in its place while the dialog is open', async () => {
		const user = userEvent.setup();
		const many = lookupOf({
			tags: [
				{ id: 't1', name: 'Steuer' },
				{ id: 't2', name: 'Lohn' },
				{ id: 't3', name: 'Auto' }
			]
		});
		const counted = (...counts: [string, number][]) => ({
			...facets,
			tags: counts.map(([id, count]) => ({ id, count }))
		});
		const { rerender } = panel(NO_FILTERS, true, {
			lookup: many,
			facets: counted(['t1', 9], ['t2', 5], ['t3', 2])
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
		const { rerender } = panel();
		let contacts = await dialog(user, m.facet_contact());
		const list = () => within(contacts).getByRole('group', { name: m.facet_contacts() });
		const before = rows(list());
		expect(before.slice(0, 3)).toEqual(['N Nord Versorger 5', 'S Süd Wasser 3', 'B Bahn 1']);
		await rerender({ filters: { ...NO_FILTERS, contacts: ['mitte', 'süd'] } });
		expect(rows(list())).toEqual(before);
		await user.click(within(contacts).getByRole('button', { name: m.facet_done() }));
		await left('dialog');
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
		const first = panel(NO_FILTERS, true, { lookup: closedLookup });
		let tags = await dialog(user, m.facet_tags());
		expect(within(tags).queryByRole('button', { name: /^Lohn/ })).toBeNull();
		first.unmount();
		panel({ ...NO_FILTERS, tags: ['t2'] }, true, { lookup: closedLookup });
		tags = await dialog(user, m.facet_tags());
		const lohn = within(tags).getByRole('button', { name: /^Lohn/ });
		expect(lohn.getAttribute('aria-pressed')).toBe('true');
	});

	it('keeps a chosen value, and shows no counts and folds nothing while searching', async () => {
		const user = userEvent.setup();
		panel({ ...NO_FILTERS, contacts: ['post'] }, false);
		const contacts = await dialog(user, m.facet_contact());
		expect(
			within(contacts).getByRole('checkbox', { name: /Post/ }).getAttribute('aria-checked')
		).toBe('true');
		expect(within(contacts).queryByText('5')).toBeNull();
		expect(within(contacts).queryByText(m.filter_dialog_count({ count: '12' }))).toBeNull();
		expect(rows(within(contacts).getByRole('group', { name: m.facet_contacts() }))).toHaveLength(8);
	});

	it('shows how many of all documents the filters leave, and resets them', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, topics: ['p1'] }, true, { shown: 12, total: 30 });
		expect(screen.getByText(m.filters_shown_of({ shown: '12', total: '30' }))).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.filters_reset() }));
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('says how many the filters leave alone while it does not know of how many', () => {
		panel({ ...NO_FILTERS, topics: ['p1'] }, true, { shown: 12, total: null });
		expect(screen.getByText(m.documents_total({ count: '12' }))).toBeTruthy();
	});

	it('says no count at its foot while searching by words, as its dialog', () => {
		panel({ ...NO_FILTERS, topics: ['p1'] }, false, { shown: 12, total: 30 });
		expect(screen.queryByText(m.filters_shown_of({ shown: '12', total: '30' }))).toBeNull();
		expect(screen.queryByText(m.documents_total({ count: '12' }))).toBeNull();
		expect(screen.getByRole('button', { name: m.filters_reset() })).toBeTruthy();
	});

	it('cannot reset what is not filtered, and leaves its foot to the sheet on a phone', () => {
		const { unmount } = panel();
		expect(
			(screen.getByRole('button', { name: m.filters_reset() }) as HTMLButtonElement).disabled
		).toBe(true);
		unmount();
		panel(NO_FILTERS, true, { footer: false });
		expect(screen.queryByRole('button', { name: m.filters_reset() })).toBeNull();
	});

	it('suggests the most frequent values that narrow the choice, as filter toggles', async () => {
		const user = userEvent.setup();
		const { onchange } = panel();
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
		await user.click(chips[2]);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, tags: ['t1'] });
	});

	it('suggests no second value of a kind where one must match, nor while searching', () => {
		const { unmount } = panel({ ...NO_FILTERS, contacts: ['nord'], types: ['k1'] });
		const often = screen.getByRole('group', { name: m.filter_suggestions() });
		expect(within(often).queryByRole('button', { name: /Süd/ })).toBeNull();
		expect(within(often).queryByRole('button', { name: /Rechnung/ })).toBeNull();
		unmount();
		panel(NO_FILTERS, false);
		expect(screen.queryByRole('group', { name: m.filter_suggestions() })).toBeNull();
	});

	it('moves a value on with each tap: chosen, left out, neither', async () => {
		const user = userEvent.setup();
		const { onchange, rerender } = panel();
		const contacts = await dialog(user, m.facet_contact());
		const nord = () => within(contacts).getByRole('checkbox', { name: /Nord/ });
		expect(nord().getAttribute('aria-checked')).toBe('false');
		await user.click(nord());
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['nord'] });
		await rerender({ filters: { ...NO_FILTERS, contacts: ['nord'] } });
		expect(nord().getAttribute('aria-checked')).toBe('true');
		await user.click(nord());
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, notContacts: ['nord'] });
		await rerender({ filters: { ...NO_FILTERS, notContacts: ['nord'] } });
		// Left out: "nicht" to hear.
		expect(nord().getAttribute('aria-checked')).toBe('mixed');
		expect(nord().textContent).toContain(m.filter_not());
		await user.click(nord());
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
		// A group the same, as its chip.
		const versorger = within(contacts).getByRole('button', { name: /^Versorger/ });
		await rerender({ filters: { ...NO_FILTERS, notContactGroups: ['g1'] } });
		expect(versorger.getAttribute('aria-pressed')).toBe('mixed');
		await user.click(versorger);
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('shows a value left out and the documents without a kind as their chips', async () => {
		const user = userEvent.setup();
		const filters = { ...NO_FILTERS, notContacts: ['nord'], without: ['contact' as const] };
		const { onchange } = panel({ ...filters, notTags: ['t1'] });
		const contact = row(m.facet_contact());
		const nord = within(contact).getByRole('button', {
			name: m.filter_not_remove({ name: 'Nord' })
		});
		expect(nord.closest('span')?.className).toContain('border-dashed');
		expect(nord.closest('span')?.textContent).toContain(m.filter_not());
		await user.click(
			within(contact).getByRole('button', {
				name: m.filter_remove({ name: m.filter_without_contact() })
			})
		);
		expect(onchange).toHaveBeenLastCalledWith({ ...filters, notTags: ['t1'], without: [] });
		// A tag left out in its colour, marked.
		const steuer = within(row(m.facet_tags())).getByRole('button', {
			name: m.filter_not_remove({ name: 'Steuer' })
		});
		expect(steuer.closest('span')?.getAttribute('style')).toContain('--tag-amber-foreground');
		expect(steuer.closest('span')?.className).toContain('border-dashed');
	});

	it('takes the documents without a contact too, with their count, and lets them go', async () => {
		const user = userEvent.setup();
		const { onchange, rerender } = panel();
		const contacts = await dialog(user, m.facet_contact());
		const lacking = within(contacts).getByRole('button', {
			name: new RegExp(`^${m.filter_without_contact()}`)
		});
		expect(lacking.textContent).toContain('2');
		expect(lacking.getAttribute('aria-pressed')).toBe('false');
		await user.click(lacking);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, without: ['contact'] });
		await rerender({ filters: { ...NO_FILTERS, without: ['contact'] } });
		expect(lacking.getAttribute('aria-pressed')).toBe('true');
		await user.click(lacking);
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('has a row of the spaces where there are several, and one of the status', async () => {
		const user = userEvent.setup();
		const spaced = lookupOf({ spaces: [{ id: 'Familie' }, { id: 'Firma' }] });
		const { onchange } = panel({ ...NO_FILTERS, notSpaces: ['Firma'], inbox: false }, true, {
			lookup: { ...lookup, spaces: spaced.spaces }
		});
		expect(
			within(row(m.field_space())).getByRole('button', {
				name: m.filter_not_remove({ name: 'Firma' })
			})
		).toBeTruthy();
		const spaces = await dialog(user, m.field_space());
		const familie = within(spaces).getByRole('button', { name: /^Familie/ });
		await user.click(familie);
		expect(onchange).toHaveBeenLastCalledWith({
			...NO_FILTERS,
			spaces: ['Familie'],
			notSpaces: ['Firma'],
			inbox: false
		});
		await user.click(within(spaces).getByRole('button', { name: m.facet_done() }));
		await left('dialog');
		// Not in the inbox: the chip says so; a tap in the dialog lets it go.
		expect(
			within(row(m.facet_status())).getByRole('button', {
				name: m.filter_not_remove({ name: m.in_inbox() })
			})
		).toBeTruthy();
		const status = await dialog(user, m.facet_status());
		const inbox = within(status).getByRole('button', { name: new RegExp(m.in_inbox()) });
		expect(inbox.getAttribute('aria-pressed')).toBe('mixed');
		await user.click(inbox);
		expect(onchange).toHaveBeenLastCalledWith({
			...NO_FILTERS,
			notSpaces: ['Firma'],
			inbox: null
		});
	});

	it('leaves the hidden ones out by default, and lets a tap take them too', async () => {
		const user = userEvent.setup();
		const { onchange } = panel(NO_FILTERS, true);
		expect(within(row(m.facet_status())).getByText(m.facet_all_but_hidden())).toBeTruthy();
		const status = await dialog(user, m.facet_status());
		const hidden = within(status).getByRole('button', { name: new RegExp(m.status_hidden()) });
		expect(hidden.getAttribute('aria-pressed')).toBe('mixed');
		await user.click(hidden);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, hidden: 'any' });
		const expired = within(status).getByRole('button', { name: new RegExp(m.status_expired()) });
		await user.click(expired);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, expired: true });
	});

	it.each([
		['false', 'any'],
		['any', 'true'],
		['true', 'false']
	] as const)('takes the hidden ones from %s to %s with a tap', async (from, to) => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, hidden: from }, true);
		const status = await dialog(user, m.facet_status());
		await user.click(within(status).getByRole('button', { name: new RegExp(m.status_hidden()) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, hidden: to });
	});

	it('applies a complete condition at once, by its reference, and waits for a half one', async () => {
		const user = userEvent.setup();
		const sealed = sealing();
		const { onchange } = panel(NO_FILTERS, true, { lookup: withCounter });
		const conditions = await dialog(user, m.facet_conditions());
		// A condition without its field waits.
		expect(await within(conditions).findByText(m.filter_conditions_waiting())).toBeTruthy();
		await completeCondition(user, conditions);
		await waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r1' })
		);
		expect(sealed).toEqual([
			{ all: [{ field: 'field', op: 'present', field_id: 'f2', value: null }], not: false }
		]);
		expect(within(conditions).queryByText(m.filter_conditions_waiting())).toBeNull();
		// No pattern to compare with.
		const operators = await optionsOf(
			within(conditions).getByLabelText(m.rule_condition_operator())
		);
		expect(operators.map((option) => option.value)).not.toContain('matches');
	});

	it('takes no more conditions than the API does', async () => {
		const user = userEvent.setup();
		sealing();
		const all = Array.from({ length: TREE_LIMITS.conditions }, () => BETRAG);
		await knowConditions('full', { all, not: false });
		const { onchange } = panel({ ...NO_FILTERS, conditions: 'full' }, true, {
			lookup: withFields
		});
		const conditions = await dialog(user, m.facet_conditions());
		const add = (await within(conditions).findByText(m.rule_add_condition())).closest('button')!;
		expect(isOff(add)).toBe(true);
		const name = m.rule_row_condition({ number: 1 });
		await user.click(within(conditions).getByLabelText(m.rule_remove_of({ name })));
		expect(isOff(add)).toBe(false);
		await waitFor(() => expect(onchange).toHaveBeenCalled());
	});

	it('shows each condition as its chip, a lens by its name, and seals the rest of one let go', async () => {
		const user = userEvent.setup();
		const sealed = sealing();
		const lens = { field: 'lens' as const, op: 'is_not' as const, value: 'l1' };
		const fact = { field: 'fact' as const, op: 'present' as const, fact_kind: 'iban' as const };
		await knowConditions('r0', { all: [lens, fact], not: false });
		const { onchange } = panel({ ...NO_FILTERS, conditions: 'r0' }, true, {
			lenses: [{ id: 'l1', name: 'Erledigt' }]
		});
		const conditions = row(m.facet_conditions());
		const notIn = m.filter_lens_not_in({ name: 'Erledigt' });
		expect(conditions.textContent).toContain(notIn);
		await user.click(
			within(conditions).getByRole('button', { name: m.filter_remove({ name: notIn }) })
		);
		await waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r1' })
		);
		expect(sealed).toEqual([{ all: [fact], not: false }]);
	});

	it('lets a condition go though its sheet closes before the rest is sealed', async () => {
		const user = userEvent.setup();
		const seal = held();
		sealing(seal.route);
		await knowConditions('r0', { all: [BETRAG, FAELLIG], not: false });
		const filters = { ...NO_FILTERS, conditions: 'r0' };
		const { onchange, unmount } = panel(filters, true, { lookup: withFields });
		await user.click(within(row(m.facet_conditions())).getByRole('button', { name: /Betrag/ }));
		await waitFor(() => expect(seal.asked).toBe(1));
		unmount();
		seal.answer();
		await settled();
		expect(onchange.mock.calls).toEqual([[{ ...filters, conditions: 'r1' }]]);
	});

	it('shows the field of an older address among the conditions, to let it go', async () => {
		const user = userEvent.setup();
		const fielded = lookupOf({
			fields: [{ id: 'f1', name: 'Bezugszeitraum', data_type: 'period' }]
		});
		const filters = { ...NO_FILTERS, field: 'f1', fieldFrom: '2026-07-01' };
		const { onchange } = panel(filters, true, { lookup: { ...lookup, fields: fielded.fields } });
		const chip = within(row(m.facet_conditions())).getByRole('button', {
			name: /Bezugszeitraum/
		});
		await user.click(chip);
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('keeps a condition completed just before the dialog closes', async () => {
		const user = userEvent.setup();
		sealing();
		const { onchange } = panel(NO_FILTERS, true, { lookup: withCounter });
		const conditions = await dialog(user, m.facet_conditions());
		await completeCondition(user, conditions);
		await user.keyboard('{Escape}'); // closes the dialog before the moment of the seal is up
		await waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r1' })
		);
	});

	it('applies the conditions as they stand, whatever answer of a seal comes last', async () => {
		const user = userEvent.setup();
		const first = held();
		// The first answer is slow.
		const sealed = sealing((asked) => (asked === 1 ? first.route() : null));
		const { onchange } = panel(NO_FILTERS, true, { lookup: withCounter });
		const conditions = await dialog(user, m.facet_conditions());
		await completeCondition(user, conditions);
		await waitFor(() => expect(sealed).toHaveLength(1)); // r1 asked, not answered
		await choose(user, within(conditions).getByLabelText(m.rule_condition_operator()), 'missing');
		await waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r2' })
		);
		first.answer(); // the one for `present` comes now
		await settled();
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r2' });
	});

	it('opens the conditions once the API has told them', async () => {
		const user = userEvent.setup();
		const told = held();
		sealing(undefined, { told: told.route });
		panel({ ...NO_FILTERS, conditions: 'told' }, true, { lookup: withFields });
		const conditions = await dialog(user, m.facet_conditions());
		expect(within(conditions).getByRole('status').textContent).toBe(m.loading());
		expect(within(conditions).queryByLabelText(m.rule_condition_field())).toBeNull();
		told.answer({ ref: 'told', conditions: sealedAs({ all: [BETRAG, FAELLIG] }) });
		await waitFor(() =>
			expect(
				within(conditions)
					.getAllByLabelText(m.rule_condition_field())
					.map((each) => each.textContent?.trim())
			).toEqual(['Betrag', 'Fällig'])
		);
		expect(within(conditions).queryByText(m.loading())).toBeNull();
	});

	it('says of conditions that cannot be read that new ones replace them', async () => {
		const user = userEvent.setup();
		const sealed = sealing(undefined, { unread: () => problem(422) });
		const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'unread' }, true, {
			lookup: withCounter
		});
		followed(onchange, rerender);
		const conditions = await dialog(user, m.facet_conditions());
		expect(await within(conditions).findByText(m.filter_conditions_unreadable())).toBeTruthy();
		await completeCondition(user, conditions);
		await waitFor(() => expect(sealed).toEqual([{ all: [ZAEHLER], not: false }]));
		await waitFor(() =>
			expect(within(conditions).queryByText(m.filter_conditions_unreadable())).toBeNull()
		);
	});

	describe('clearing the conditions', () => {
		const fact = { field: 'fact' as const, op: 'present' as const, fact_kind: 'iban' as const };

		async function changedThenCleared(seal?: () => unknown) {
			const user = userEvent.setup();
			const sealed = sealing(seal);
			await knowConditions('r0', { all: [fact], not: false });
			const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'r0' }, true, {
				lookup: withCounter
			});
			const conditions = await dialog(user, m.facet_conditions());
			await choose(user, within(conditions).getByLabelText(m.rule_condition_operator()), 'missing');
			return { user, sealed, onchange, rerender, conditions };
		}

		it('stays cleared when a change still waited for its seal', async () => {
			const { user, sealed, onchange, conditions } = await changedThenCleared();
			await user.click(within(conditions).getByRole('button', { name: m.filter_dialog_clear() }));
			await user.keyboard('{Escape}'); // seals at once what still waits
			await left('dialog');
			await settled();
			expect(sealed).toEqual([]);
			expect(onchange.mock.calls.map(([filters]) => filters.conditions)).toEqual([null]);
		});

		it('stays cleared when the seal of a change was asked but not answered yet', async () => {
			const seal = held();
			const { user, sealed, onchange, conditions } = await changedThenCleared(seal.route);
			await waitFor(() => expect(sealed.length).toBe(1));
			await user.click(within(conditions).getByRole('button', { name: m.filter_dialog_clear() }));
			seal.answer();
			await settled();
			await settled();
			expect(onchange.mock.calls.map(([filters]) => filters.conditions)).toEqual([null]);
		});

		it('says no more why a change of them did not apply', async () => {
			const { user, conditions } = await changedThenCleared(() => {
				throw new TypeError('Failed to fetch');
			});
			expect(await within(conditions).findByText(m.error_network())).toBeTruthy();
			await user.click(within(conditions).getByRole('button', { name: m.filter_dialog_clear() }));
			expect(within(conditions).queryByText(m.error_network())).toBeNull();
		});

		it('takes a condition completed before the filters follow', async () => {
			const seal = held();
			const { user, onchange, rerender, conditions } = await changedThenCleared(seal.route);
			await user.click(within(conditions).getByRole('button', { name: m.filter_dialog_clear() }));
			await completeCondition(user, conditions);
			await waitFor(() => expect(seal.asked).toBe(1));
			await rerender({ filters: NO_FILTERS });
			seal.answer();
			await waitFor(() =>
				expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r1' })
			);
		});

		it('starts the dialog anew, and none of them comes back with the next change', async () => {
			const user = userEvent.setup();
			const sealed = sealing();
			await knowConditions('r0', { all: [BETRAG, FAELLIG], not: false });
			const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'r0' }, true, {
				lookup: withFields
			});
			followed(onchange, rerender);
			const conditions = await dialog(user, m.facet_conditions());
			const clear = within(conditions).getByRole('button', { name: m.filter_dialog_clear() });
			await user.click(clear);
			await waitFor(() => expect(isOff(clear)).toBe(true)); // the filters hold none
			expect(await within(conditions).findByText(m.filter_conditions_waiting())).toBeTruthy();
			await completeCondition(user, conditions);
			await waitFor(() => expect(sealed).toEqual([{ all: [ZAEHLER], not: false }]));
		});
	});

	describe('the filters changed beside the dialog of the conditions before its seal is answered', () => {
		const fact = { field: 'fact' as const, op: 'present' as const, fact_kind: 'iban' as const };

		// The person changes a condition, closes the dialog (its seal is asked at once) and
		// changes the filters elsewhere; the answer comes after that.
		async function closedThenChanged(changed: Filters) {
			const user = userEvent.setup();
			const seal = held();
			sealing(seal.route);
			await knowConditions('r0', { all: [fact], not: false });
			await knowConditions('lens-ref', {
				all: [{ ...fact, fact_kind: 'customer_number' }],
				not: false
			});
			const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'r0' });
			const conditions = await dialog(user, m.facet_conditions());
			await choose(user, within(conditions).getByLabelText(m.rule_condition_operator()), 'missing');
			await user.keyboard('{Escape}');
			await waitFor(() => expect(seal.asked).toBe(1));
			await rerender({ filters: changed });
			seal.answer();
			await settled();
			await settled();
			return onchange;
		}

		it('stays without the conditions their chip let go', async () => {
			const onchange = await closedThenChanged(NO_FILTERS);
			expect(onchange).not.toHaveBeenCalled();
		});

		it('keeps the conditions chosen there instead', async () => {
			const onchange = await closedThenChanged({ ...NO_FILTERS, conditions: 'lens-ref' });
			expect(onchange).not.toHaveBeenCalled();
		});

		it('takes the conditions on the filters as they stand, keeping what changed beside them', async () => {
			const onchange = await closedThenChanged({
				...NO_FILTERS,
				contacts: ['nord'],
				conditions: 'r0'
			});
			expect(onchange).toHaveBeenLastCalledWith({
				...NO_FILTERS,
				contacts: ['nord'],
				conditions: 'r1'
			});
		});
	});

	describe('changing one condition while another change is being sealed', () => {
		/** The panel of three conditions, its page following, the answers held. */
		async function three() {
			const user = userEvent.setup();
			const seal = held();
			const sealed = sealing(seal.route);
			await knowConditions('r0', { all: [BETRAG, FAELLIG, ZAEHLER], not: false });
			const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'r0' }, true, {
				lookup: withFields
			});
			followed(onchange, rerender);
			const letGo = (name: RegExp) =>
				user.click(within(row(m.facet_conditions())).getByRole('button', { name }));
			return { user, seal, sealed, onchange, letGo };
		}

		it('lets one go by its chip after what the closed dialog changed', async () => {
			const { user, seal, sealed, onchange, letGo } = await three();
			const conditions = await dialog(user, m.facet_conditions());
			const [first] = within(conditions).getAllByLabelText(m.rule_condition_operator());
			await choose(user, first, 'missing');
			await user.keyboard('{Escape}');
			await waitFor(() => expect(seal.asked).toBe(1));
			await letGo(/Fällig/);
			seal.answer();
			await waitFor(() => expect(seal.asked).toBe(2));
			seal.answer(undefined, 1);
			await waitFor(() =>
				expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r2' })
			);
			const missing = { ...BETRAG, op: 'missing' as const };
			expect(sealed).toEqual([
				{ all: [missing, FAELLIG, ZAEHLER], not: false },
				// The rest of what the API answered to the first.
				sealedAs({ all: [missing, ZAEHLER] })
			]);
		});

		it('opens the dialog without one let go by its chip, once that is through', async () => {
			const { user, seal, letGo } = await three();
			await letGo(/Betrag/);
			await waitFor(() => expect(seal.asked).toBe(1));
			const conditions = await dialog(user, m.facet_conditions());
			expect(within(conditions).queryByLabelText(m.rule_condition_operator())).toBeNull();
			seal.answer();
			await waitFor(() =>
				expect(within(conditions).getAllByLabelText(m.rule_condition_operator())).toHaveLength(2)
			);
		});
	});

	it('takes the problem under the tree back once a condition is sealed', async () => {
		const user = userEvent.setup();
		let refuse = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/conditions': async (request) => {
					if (refuse) return problem(422, { code: 'conditions_too_long', detail: 'too long' });
					const { conditions } = (await request.json()) as {
						conditions: Parameters<typeof sealedAs>[0];
					};
					return { ref: 'r1', conditions: sealedAs(conditions) };
				}
			})
		);
		const { onchange } = panel(NO_FILTERS, true, { lookup: withCounter });
		const conditions = await dialog(user, m.facet_conditions());
		await completeCondition(user, conditions);
		await within(conditions).findByText(m.reason_conditions_too_long());
		refuse = false;
		await choose(user, within(conditions).getByLabelText(m.rule_condition_operator()), 'missing');
		await waitFor(() => expect(onchange).toHaveBeenCalled());
		expect(within(conditions).queryByText(m.reason_conditions_too_long())).toBeNull();
	});

	describe('closing the dialog of the conditions before a seal is done', () => {
		async function closedAfterCompleting(answer: Route) {
			const user = userEvent.setup();
			vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/conditions': answer }));
			const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
			const { onchange } = panel(NO_FILTERS, true, { lookup: withCounter });
			const conditions = await dialog(user, m.facet_conditions());
			await completeCondition(user, conditions);
			await user.keyboard('{Escape}'); // closes before the moment of the seal is up
			await left('dialog');
			await settled();
			await settled();
			return { told, onchange };
		}

		it('tells why the API refused the condition, by a toast', async () => {
			const { told, onchange } = await closedAfterCompleting(() =>
				problem(422, { code: 'conditions_too_long', detail: 'too long' })
			);
			expect(onchange).not.toHaveBeenCalled();
			expect(told).toHaveBeenCalledOnce();
			expect(told).toHaveBeenCalledWith(m.reason_conditions_too_long());
		});

		it('tells that the server cannot be reached, by a toast', async () => {
			const { told, onchange } = await closedAfterCompleting(offline);
			expect(onchange).not.toHaveBeenCalled();
			expect(told).toHaveBeenCalledOnce();
			expect(told).toHaveBeenCalledWith(m.error_network());
		});
	});
});
