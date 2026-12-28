/**
 * The master data, facets and helpers the tests of the filter bar share (`FilterPanel`,
 * `FilterSearch`, `PeriodFacet` in the bar, `ActiveFilters`): contacts of two groups, two types,
 * tags with a child, a topic; counts of a choice of twelve documents over two years.
 */
import { render, screen, within } from '@testing-library/svelte';
import type { userEvent } from '@testing-library/user-event';
import { tick } from 'svelte';
import { vi, type Mock } from 'vitest';
import type { components } from '#lib/api/schema.ts';
// The panel loads them when their dialog opens; no test waits for that.
import '#lib/components/FilterConditions.svelte';
import FilterPanel from '#lib/components/FilterPanel.svelte';
import { NO_FILTERS, type Filters } from '#lib/filters.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, type Route } from '#lib/testing/api.ts';
import { fieldOf, lookupOf, tagAt } from '#lib/testing/master-data.ts';
import { sealedAs } from '#lib/testing/refs.ts';
import { choose } from '#lib/testing/select.ts';

export type Facets = components['schemas']['DocumentFacetsOut'];

export const lookup = lookupOf({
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
		tagAt('t1', ['Steuer'], null, { color: 'amber' }),
		tagAt('t2', ['Steuer', 'Lohn'], 't1'),
		tagAt('g1', ['Versorger'], null, { scope: 'contact', color: 'blue' }),
		tagAt('g1a', ['Versorger', 'Wasser'], 'g1', { scope: 'contact' }),
		tagAt('g2', ['Finanzen'], null, { scope: 'document_type' }),
		tagAt('p1', ['Wohnung'], null, { scope: 'topic' })
	],
	fields: [],
	spaces: [],
	users: []
});

export const facets: Facets = {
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

/** The filter panel with the master data and counts from above: what it told its page, and what
 * `render` gives. */
export function panel(
	filters: Filters = NO_FILTERS,
	showCounts = true,
	extra: {
		shown?: number | null;
		total?: number | null;
		footer?: boolean;
		facets?: Facets | null;
		lookup?: typeof lookup;
		lenses?: { id: string; name: string }[];
	} = {}
) {
	const onchange = vi.fn<Change>();
	const shown = render(FilterPanel, { filters, lookup, facets, showCounts, onchange, ...extra });
	return { onchange, ...shown };
}

/** What a part of the bar tells its page: the filters changed. */
export type Change = (filters: Filters) => unknown;

/** From now on the page takes what `onchange` tells it: `rerender` (of `render`) brings the
 * filters back a moment later, as a navigation does. */
export function followed(
	onchange: Mock<Change>,
	rerender: (props: { filters: Filters }) => Promise<void>
): void {
	onchange.mockImplementation(async (filters) => {
		await tick();
		await rerender({ filters });
	});
}

/** The master data with one field more, "Zähler", to ask for in a condition. */
export const withCounter = {
	...lookup,
	fields: [fieldOf({ id: 'f2', name: 'Zähler', key: 'zaehler' })]
};

/** The master data with three fields, `BETRAG`, `FAELLIG` and `ZAEHLER` the conditions that a
 * document has a value for them. */
export const withFields = {
	...lookup,
	fields: [
		fieldOf({ id: 'f1', name: 'Betrag', data_type: 'amount' }),
		fieldOf({ id: 'f3', name: 'Fällig', data_type: 'date' }),
		...withCounter.fields
	]
};
const present = (id: string) => ({
	field: 'field' as const,
	op: 'present' as const,
	field_id: id,
	value: null
});
export const BETRAG = present('f1');
export const FAELLIG = present('f3');
export const ZAEHLER = present('f2');

/** Fills the empty condition of `conditions` (the dialog of the conditions): whether a document
 * has a value for "Zähler". */
export async function completeCondition(
	user: ReturnType<typeof userEvent.setup>,
	conditions: HTMLElement
) {
	await choose(user, await within(conditions).findByLabelText(m.rule_condition_field()), 'Zähler');
	await choose(user, within(conditions).getByLabelText(m.rule_condition_operator()), 'present');
}

/** The API that seals conditions, by the references `r1`, `r2` and so on: gives what it was asked
 * to seal. `before` runs ahead of each answer, with how many were asked for (the `route` of `held`
 * keeps one back). `told` answers for the references the page has not met. */
export function sealing(
	before: (asked: number) => unknown = () => null,
	told: Record<string, Route> = {}
): unknown[] {
	const sealed: unknown[] = [];
	vi.stubGlobal(
		'fetch',
		fakeApi({
			...Object.fromEntries(
				Object.entries(told).map(([ref, route]) => [
					`GET /api/v1/documents/conditions/${ref}`,
					route
				])
			),
			'POST /api/v1/documents/conditions': async (request) => {
				const { conditions } = (await request.json()) as {
					conditions: Parameters<typeof sealedAs>[0];
				};
				const asked = sealed.push(conditions);
				await before(asked);
				return { ref: `r${asked}`, conditions: sealedAs(conditions) };
			}
		})
	);
	return sealed;
}

/** The row of a kind, or the period, by its name. */
export function row(title: string): HTMLElement {
	return screen.getByRole('group', { name: title });
}
/** The period's part of the bar (its months are a group of their own). */
export const section = row;

/** Opens the dialog of a kind with the "›" of its row. */
export async function dialog(user: ReturnType<typeof userEvent.setup>, title: string) {
	await user.click(screen.getByRole('button', { name: m.facet_open({ kind: title }) }));
	return screen.findByRole('dialog', { name: title });
}

/** The name of a month of 2026 (`index` from 0) as its bar says it, with its count. */
export function monthName(index: number): RegExp {
	return new RegExp(`^${formatDate(new Date(2026, index, 1), { month: 'long', year: 'numeric' })}`);
}

/** The rows of a dialog's values, each as its text. */
export function rows(scope: HTMLElement): string[] {
	return within(scope)
		.getAllByRole('checkbox')
		.map((row) => row.closest('label, button')?.textContent?.replace(/\s+/g, ' ').trim() ?? '');
}
