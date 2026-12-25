// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import FilterPanel from '#lib/components/FilterPanel.svelte';
import { mostFirst, valuesByKind } from '#lib/filter-values.ts';
import { NO_FILTERS, type Filters } from '#lib/filters.ts';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';

// The language of the lists is Swedish, which puts "Ä" after "Z".
vi.mock('#lib/i18n.ts', async (original) => ({
	...(await original<typeof import('#lib/i18n.ts')>()),
	listLocale: () => 'sv-SE'
}));

type Facets = components['schemas']['DocumentFacetsOut'];

const lookup = lookupOf({
	contacts: [
		{ id: 'c1', name: 'Ärzte Muster', group_ids: [] },
		{ id: 'c2', name: 'Zahnarzt Muster', group_ids: [] },
		{ id: 'c3', name: 'Muster Bank', group_ids: [] }
	],
	documentTypes: [{ id: 'k1', name: 'Rechnung' }],
	tags: [
		{ id: 't1', name: 'Ärger Muster' },
		{ id: 't2', name: 'Zahn Muster' },
		{ id: 't3', name: 'Alt Muster', closed: true },
		{ id: 'g1', name: 'Versorger', scope: 'contact' }
	],
	spaces: [{ id: 's1', name: 'Haushalt' }],
	fields: [{ id: 'f1', name: 'Zählerstand' }]
});

const facets: Facets = {
	total: 12,
	contacts: [
		{ id: 'c1', count: 2 },
		{ id: 'c2', count: 2 },
		{ id: 'c3', count: 8 }
	],
	document_types: [],
	contact_groups: [{ id: 'g1', count: 3 }],
	document_type_groups: [],
	topics: [],
	tags: [
		{ id: 't1', count: 4 },
		{ id: 't2', count: 4 }
	],
	years: [
		{ year: 2025, count: 2, months: [] },
		{ year: 2026, count: 10, months: [] }
	],
	undated: 0
};

const names = (values: readonly { label: string }[]) => values.map((value) => value.label);

describe('mostFirst', () => {
	it('puts most first, then the names in the order of the language of the lists', () => {
		const values = [
			{ label: 'Ärzte', count: 2 },
			{ label: 'Bank', count: 8 },
			{ label: 'Zahnarzt', count: 2 }
		];
		expect(names(values.toSorted(mostFirst))).toEqual(['Bank', 'Zahnarzt', 'Ärzte']);
	});

	it('sorts by name alone where nothing is counted', () => {
		const values = [
			{ label: 'Ärzte', count: null },
			{ label: 'Zahnarzt', count: null },
			{ label: 'Bank', count: null }
		];
		expect(names(values.toSorted(mostFirst))).toEqual(['Bank', 'Zahnarzt', 'Ärzte']);
	});
});

describe('valuesByKind', () => {
	it('counts each value from the facets, most first, and nothing the facets leave out', () => {
		const values = valuesByKind(lookup, facets, true, NO_FILTERS, undefined);
		expect(values.contacts.map(({ label, count }) => [label, count])).toEqual([
			['Muster Bank', 8],
			['Zahnarzt Muster', 2],
			['Ärzte Muster', 2]
		]);
		expect(names(values.tags)).toEqual(['Zahn Muster', 'Ärger Muster']);
		expect(values.types.map(({ count }) => count)).toEqual([0]);
		expect(names(values.contactGroups)).toEqual(['Versorger']);
		expect(names(values.years)).toEqual(['2026', '2025']);
	});

	it('counts nothing while searching by words, and sorts by name then', () => {
		const values = valuesByKind(lookup, facets, false, NO_FILTERS, undefined);
		expect(values.contacts.map(({ label, count }) => [label, count])).toEqual([
			['Muster Bank', null],
			['Zahnarzt Muster', null],
			['Ärzte Muster', null]
		]);
		expect(values.years.every((year) => year.count === null)).toBe(true);
	});

	it('offers a closed tag only while it is chosen or left out, to take it off', () => {
		const tags = (filters: Partial<Filters>) =>
			names(valuesByKind(lookup, facets, true, { ...NO_FILTERS, ...filters }, undefined).tags);
		expect(tags({})).not.toContain('Alt Muster');
		expect(tags({ tags: ['t3'] })).toContain('Alt Muster');
		expect(tags({ notTags: ['t3'] })).toContain('Alt Muster');
	});

	it('names every tag by its id, a closed one too', () => {
		const { tagById } = valuesByKind(lookup, facets, true, NO_FILTERS, undefined);
		expect(tagById.get('t3')?.name).toBe('Alt Muster');
	});

	it('names the spaces from two on', () => {
		const spaces = (...known: { id: string; name: string }[]) =>
			names(valuesByKind(lookupOf({ spaces: known }), null, false, NO_FILTERS, undefined).spaces);
		expect(spaces({ id: 's1', name: 'Haushalt' })).toEqual([]);
		expect(spaces({ id: 's1', name: 'Haushalt' }, { id: 's2', name: 'Büro' })).toEqual([
			'Büro',
			'Haushalt'
		]);
	});
});

describe('one order wherever the filters show their values', () => {
	it('lists the same values in the same order in the search, the dialog and the chips', async () => {
		const user = userEvent.setup();
		render(FilterPanel, {
			filters: NO_FILTERS,
			lookup,
			facets,
			showCounts: true,
			onchange: vi.fn()
		});
		await user.type(screen.getByRole('combobox', { name: m.filter_search() }), 'muster');
		const options = (group: string) =>
			within(screen.getByRole('group', { name: group }))
				.getAllByRole('option')
				.map((option) => option.textContent?.replace(/\s+/g, ' ').trim());
		expect(options(m.facet_contacts())).toEqual([
			expect.stringMatching(/Muster Bank 8$/),
			expect.stringMatching(/Zahnarzt Muster 2$/),
			expect.stringMatching(/Ärzte Muster 2$/)
		]);
		expect(options(m.facet_tags())).toEqual([
			expect.stringMatching(/^Zahn Muster 4$/),
			expect.stringMatching(/^Ärger Muster 4$/)
		]);
		await user.keyboard('{Escape}');

		const open = async (kind: string) => {
			await user.click(screen.getByRole('button', { name: m.facet_open({ kind }) }));
			return screen.findByRole('dialog', { name: kind });
		};
		const contacts = await open(m.facet_contact());
		expect(
			within(contacts)
				.getAllByRole('checkbox')
				.map((box) => box.closest('label, button')?.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([
			expect.stringMatching(/ Muster Bank 8$/),
			expect.stringMatching(/ Zahnarzt Muster 2$/),
			expect.stringMatching(/ Ärzte Muster 2$/)
		]);
		await user.keyboard('{Escape}');
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

		const tags = await open(m.facet_tags());
		expect(
			within(within(tags).getByRole('group', { name: m.facet_tags() }))
				.getAllByRole('button')
				.map((chip) => chip.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([expect.stringMatching(/^Zahn Muster/), expect.stringMatching(/^Ärger Muster/)]);
	});
});
