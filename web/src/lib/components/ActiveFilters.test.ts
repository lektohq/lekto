import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { monthPeriod, NO_FILTERS, type Filters } from '#lib/filters.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { toast } from 'svelte-sonner';
import { lookupOf } from '#lib/testing/master-data.ts';
import {
	BETRAG,
	FAELLIG,
	facets,
	followed,
	lookup,
	panel,
	row,
	sealing,
	withFields,
	ZAEHLER,
	type Change
} from '#lib/testing/filter-bar.ts';
import { knowConditions, sealedAs } from '#lib/testing/refs.ts';
import { settled } from '#lib/testing/time.ts';
import ActiveFilters from './ActiveFilters.svelte';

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

	it('draws a contact with its initials and a type with its icon, as the bar does', () => {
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

	describe('while the rest of a condition let go is being sealed', () => {
		/** The chips of three conditions and a contact, "Betrag" let go, the answer still held. */
		async function lettingGo() {
			const user = userEvent.setup();
			const seal = held();
			const sealed = sealing(seal.route);
			await knowConditions('r0', { all: [BETRAG, FAELLIG, ZAEHLER], not: false });
			const filters = { ...NO_FILTERS, contacts: ['nord'], conditions: 'r0' };
			const onchange = vi.fn<Change>();
			const { rerender } = render(ActiveFilters, { filters, lookup: withFields, onchange });
			followed(onchange, rerender);
			const letGo = (name: RegExp) => user.click(screen.getByRole('button', { name }));
			await letGo(/Betrag/);
			await waitFor(() => expect(seal.asked).toBe(1));
			return { user, seal, sealed, filters, onchange, letGo };
		}

		it('keeps what else changed meanwhile', async () => {
			const { seal, filters, onchange, letGo } = await lettingGo();
			await letGo(/Nord/);
			seal.answer();
			await waitFor(() =>
				expect(onchange).toHaveBeenLastCalledWith({ ...filters, contacts: [], conditions: 'r1' })
			);
		});

		it('lets a second one go after it, from what it leaves', async () => {
			const { seal, sealed, filters, onchange, letGo } = await lettingGo();
			await letGo(/Fällig/);
			seal.answer();
			await waitFor(() => expect(seal.asked).toBe(2));
			seal.answer(undefined, 1);
			await waitFor(() =>
				expect(onchange).toHaveBeenLastCalledWith({ ...filters, conditions: 'r2' })
			);
			expect(sealed).toEqual([
				{ all: [FAELLIG, ZAEHLER], not: false },
				sealedAs({ all: [ZAEHLER] })
			]);
		});

		it('takes a second tap on the same chip as none', async () => {
			const { seal, filters, onchange, letGo } = await lettingGo();
			await letGo(/Betrag/);
			seal.answer();
			await waitFor(() => expect(onchange).toHaveBeenCalled());
			await settled();
			expect(onchange.mock.calls).toEqual([[{ ...filters, conditions: 'r1' }]]);
			expect(seal.asked).toBe(1);
		});

		it('leaves the filters reset meanwhile as they are', async () => {
			const { user, seal, onchange } = await lettingGo();
			await user.click(screen.getByRole('button', { name: m.filter_reset() }));
			seal.answer();
			await settled();
			expect(onchange.mock.calls).toEqual([[NO_FILTERS]]);
		});
	});

	it('shows what a lens keeps as chips only: none to let go, and no reset', () => {
		const filters = { ...NO_FILTERS, contacts: ['nord'] };
		render(ActiveFilters, { filters, lookup, readonly: true });
		expect(screen.getByText('Nord')).toBeTruthy();
		expect(screen.queryByRole('button')).toBeNull();
	});

	it('keeps a condition and says why where the rest cannot be sealed', async () => {
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		sealing();
		await knowConditions('r0', { all: [BETRAG, FAELLIG], not: false });
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'POST /api/v1/documents/conditions': () => problem(500, { detail: 'boom' }) })
		);
		const onchange = vi.fn<Change>();
		const filters = { ...NO_FILTERS, conditions: 'r0' };
		render(ActiveFilters, { filters, lookup: withFields, onchange });
		await userEvent.click(screen.getByRole('button', { name: /Betrag/ }));
		await vi.waitFor(() => expect(told).toHaveBeenCalled());
		expect(told.mock.calls[0]?.[0]).toContain('boom');
		expect(onchange).not.toHaveBeenCalled();
		expect(screen.getByRole('button', { name: /Betrag/ })).toBeTruthy();
	});

	it('shows nothing while nothing is chosen, and no lane', () => {
		const { container } = render(ActiveFilters, { filters: NO_FILTERS, lookup, onchange: vi.fn() });
		expect(container.textContent?.trim()).toBe('');
		for (const label of [m.lane_green(), m.lane_yellow(), m.lane_red(), m.lane_running()]) {
			expect(screen.queryByRole('button', { name: label })).toBeNull();
		}
	});
});
