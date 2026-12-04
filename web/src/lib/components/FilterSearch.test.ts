import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { NO_FILTERS, yearPeriod, type Filters } from '#lib/filters.ts';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';
import { coarsePointer } from '#lib/touch.svelte.ts';
import { dialog, facets, lookup, panel } from '#lib/testing/filter-bar.ts';
import FilterPanel from './FilterPanel.svelte';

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

	it('shows two values of one name, each to choose (WF-07)', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn<(filters: Filters) => void>();
		const twins = lookupOf({
			contacts: [
				{ id: 'c1', name: 'Muster Bank', group_ids: [] },
				{ id: 'c2', name: 'Muster Bank', group_ids: [] }
			]
		});
		const shown = render(FilterPanel, {
			filters: NO_FILTERS,
			lookup: twins,
			facets,
			showCounts: false,
			onchange
		});
		await user.type(field(), 'bank');
		const options = screen.getAllByRole('option', { name: /Muster Bank/ });
		expect(options).toHaveLength(2);
		await user.click(options[1]);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['c2'] });
		// Both stand as chips of their row, each to let go of on its own.
		await shown.rerender({ filters: { ...NO_FILTERS, contacts: ['c1', 'c2'] } });
		const remove = within(screen.getByRole('group', { name: m.facet_contact() })).getAllByRole(
			'button',
			{ name: m.filter_remove({ name: 'Muster Bank' }) }
		);
		expect(remove).toHaveLength(2);
		await user.click(remove[0]);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['c2'] });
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
