import { screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { NO_FILTERS, yearPeriod } from '#lib/filters.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { fieldOf, lookupOf } from '#lib/testing/master-data.ts';
import { asTold, sealedAs } from '#lib/testing/refs.ts';
import { settled } from '#lib/testing/time.ts';
import { coarsePointer } from '#lib/touch.svelte.ts';
import {
	BETRAG,
	dialog,
	FAELLIG,
	followed,
	panel,
	sealing,
	withCounter,
	withFields,
	ZAEHLER
} from '#lib/testing/filter-bar.ts';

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
		const { onchange } = panel();
		await user.type(field(), 'o');
		const options = screen.getAllByRole('option');
		expect(options[0].getAttribute('aria-selected')).toBe('true');
		await user.keyboard('{ArrowDown}');
		expect(field().getAttribute('aria-activedescendant')).toBe(options[1].id);
		expect(options[1].textContent).toContain('Nord');
		await user.keyboard('{Enter}');
		expect(onchange.mock.calls).toEqual([[{ ...NO_FILTERS, contacts: ['nord'] }]]);
		expect((field() as HTMLInputElement).value).toBe('');
	});

	it('moves the mark on from the last to the first and back, new words to the first', async () => {
		const user = userEvent.setup();
		panel();
		await user.type(field(), 'o');
		const options = screen.getAllByRole('option');
		const marked = () => screen.getByRole('option', { selected: true });
		await user.keyboard('{ArrowUp}');
		expect(marked()).toBe(options.at(-1));
		await user.keyboard('{ArrowDown}');
		expect(marked()).toBe(options[0]);
		await user.keyboard('{ArrowDown}');
		expect(marked().textContent).toContain('Nord');
		await user.keyboard('r');
		const fewer = screen.getAllByRole('option');
		expect(fewer).toHaveLength(2);
		expect(marked()).toBe(fewer[0]);
	});

	it('chooses a group, a year or lets a chosen value go', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, contacts: ['nord'] });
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
		// Chosen: a check mark to see, a word to hear (no label on an svg without a role).
		const nord = screen.getByRole('option', { name: new RegExp(m.filter_search_chosen()) });
		expect(nord.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true');
		expect(nord.querySelector('svg[aria-label]')).toBeNull();
		await user.keyboard('{Enter}');
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	it('lets a chosen year go', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, ...yearPeriod(2025), period: null });
		await user.type(field(), '2025{Enter}');
		expect(onchange.mock.calls).toEqual([[{ ...NO_FILTERS, period: null }]]);
	});

	it('says why a field was not taken, and keeps the words', async () => {
		const user = userEvent.setup();
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/conditions': () => problem(500, { detail: 'boom' })
			})
		);
		const { onchange } = panel(NO_FILTERS, true, { lookup: withFields });
		await user.type(field(), 'betrag{Enter}');
		await waitFor(() => expect(told).toHaveBeenCalledExactlyOnceWith('boom'));
		expect(onchange).not.toHaveBeenCalled();
		expect((field() as HTMLInputElement).value).toBe('betrag');
	});

	it('takes a field as a condition, and lets the field of an older address go', async () => {
		const user = userEvent.setup();
		const sealed = sealing();
		const period = fieldOf({ id: 'f1', name: 'Bezugszeitraum', data_type: 'period' });
		const filters = { ...NO_FILTERS, field: 'f1', fieldFrom: '2026-07-01', fieldTo: '2026-09-30' };
		const { onchange } = panel(filters, true, {
			lookup: { ...withCounter, fields: [period, ...withCounter.fields] }
		});
		// A field found: the documents with a value for it, by the reference of the conditions.
		await user.type(field(), 'zähler{Enter}');
		await waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith({ ...filters, conditions: 'r1' })
		);
		expect(sealed).toEqual([
			{ all: [{ field: 'field', op: 'present', field_id: 'f2', value: null }], not: false }
		]);
		// The field of the older address taken again lets it go, with its period.
		await user.type(field(), 'bezugs{Enter}');
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});

	describe('while the conditions with a field taken are being sealed', () => {
		/** A contact chosen and "Betrag" taken, the answer still held. */
		async function taking() {
			const user = userEvent.setup();
			const seal = held();
			const sealed = sealing(seal.route);
			const { onchange, rerender, unmount } = panel({ ...NO_FILTERS, contacts: ['nord'] }, true, {
				lookup: withFields
			});
			followed(onchange, rerender);
			await user.type(field(), 'betrag{Enter}');
			await waitFor(() => expect(seal.asked).toBe(1));
			return { user, seal, sealed, onchange, unmount };
		}

		it('takes it though the sheet of the bar closes', async () => {
			const { seal, onchange, unmount } = await taking();
			onchange.mockReset();
			unmount();
			seal.answer();
			await settled();
			expect(onchange.mock.calls).toEqual([
				[{ ...NO_FILTERS, contacts: ['nord'], conditions: 'r1' }]
			]);
		});

		it('keeps what else changed, and the words typed since', async () => {
			const { user, seal, onchange } = await taking();
			await user.keyboard('{Escape}nord{Enter}'); // lets the contact go
			await user.type(field(), 'west');
			seal.answer();
			await waitFor(() =>
				expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r1' })
			);
			expect((field() as HTMLInputElement).value).toBe('west');
		});

		it('takes a second field after it, beside the first', async () => {
			const { user, seal, sealed, onchange } = await taking();
			await user.keyboard('{Escape}fällig{Enter}');
			seal.answer();
			await waitFor(() => expect(seal.asked).toBe(2));
			seal.answer(undefined, 1);
			await waitFor(() =>
				expect(onchange).toHaveBeenLastCalledWith({
					...NO_FILTERS,
					contacts: ['nord'],
					conditions: 'r2'
				})
			);
			// The page sends the first back as the API answered with it.
			expect(sealed).toEqual([
				{ all: [BETRAG], not: false },
				{ all: [asTold(BETRAG), FAELLIG], not: false }
			]);
		});
	});

	it('takes fields beside conditions the API tells only later', async () => {
		const user = userEvent.setup();
		const told = held();
		const sealed = sealing(undefined, { late: told.route });
		const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'late' }, true, {
			lookup: withFields
		});
		followed(onchange, rerender);
		await user.type(field(), 'fällig{Enter}');
		await user.keyboard('{Escape}zähler{Enter}');
		expect(sealed).toEqual([]);
		told.answer({ ref: 'late', conditions: sealedAs({ all: [BETRAG] }) });
		await waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, conditions: 'r2' })
		);
		expect(sealed).toEqual([
			{ all: [asTold(BETRAG), FAELLIG], not: false },
			{ all: [asTold(BETRAG), asTold(FAELLIG), ZAEHLER], not: false }
		]);
	});

	it('leaves the filters reset before the API told the conditions as they are', async () => {
		const user = userEvent.setup();
		const told = held();
		const sealed = sealing(undefined, { reset: told.route });
		const { onchange, rerender } = panel({ ...NO_FILTERS, conditions: 'reset' }, true, {
			lookup: withFields
		});
		followed(onchange, rerender);
		await user.type(field(), 'fällig{Enter}');
		await user.click(screen.getByRole('button', { name: m.filters_reset() }));
		told.answer({ ref: 'reset', conditions: sealedAs({ all: [BETRAG] }) });
		await settled();
		expect(onchange.mock.calls).toEqual([[NO_FILTERS]]);
		expect(sealed).toEqual([]);
	});

	it('takes a field in place of conditions that cannot be read', async () => {
		const user = userEvent.setup();
		const sealed = sealing(undefined, { foreign: () => problem(422) });
		panel({ ...NO_FILTERS, conditions: 'foreign' }, true, { lookup: withFields });
		await screen.findByText(m.filter_conditions_unknown());
		await user.type(field(), 'fällig{Enter}');
		await waitFor(() => expect(sealed).toEqual([{ all: [FAELLIG], not: false }]));
	});

	it('finds every word in any order, and marks each as it is written', async () => {
		const user = userEvent.setup();
		panel(NO_FILTERS, true, {
			lookup: lookupOf({
				contacts: [
					{ id: 'c1', name: 'Muster Bäckerei', group_ids: [] },
					{ id: 'c2', name: 'İstanbul Muster', group_ids: [] }
				]
			})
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

	it('shows two values of one name, each to choose', async () => {
		const user = userEvent.setup();
		const twins = lookupOf({
			contacts: [
				{ id: 'c1', name: 'Muster Bank', group_ids: [] },
				{ id: 'c2', name: 'Muster Bank', group_ids: [] }
			]
		});
		const { onchange, rerender } = panel(NO_FILTERS, false, { lookup: twins });
		await user.type(field(), 'bank');
		const options = screen.getAllByRole('option', { name: /Muster Bank/ });
		expect(options).toHaveLength(2);
		await user.click(options[1]);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['c2'] });
		// Both stand as chips of their row, each to let go of on its own.
		await rerender({ filters: { ...NO_FILTERS, contacts: ['c1', 'c2'] } });
		const remove = within(screen.getByRole('group', { name: m.facet_contact() })).getAllByRole(
			'button',
			{ name: m.filter_remove({ name: 'Muster Bank' }) }
		);
		expect(remove).toHaveLength(2);
		await user.click(remove[0]);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, contacts: ['c2'] });
	});

	it('keeps the focus in its field after a match, but not under a finger', async () => {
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
		// Said as it comes, outside the list of options.
		const none = screen.getByText(m.filter_search_none({ words: 'xyz' }));
		expect(none.closest('[role="status"]')).not.toBeNull();
		expect(none.closest('[role="listbox"]')).toBeNull();
		await user.keyboard('{Escape}');
		expect((field() as HTMLInputElement).value).toBe('');
		expect(screen.getByRole('group', { name: m.facet_contact() })).toBeTruthy();
	});

	it('takes Escape for its words alone, not for the sheet around it as well', async () => {
		const user = userEvent.setup();
		panel();
		await user.type(field(), 'nord');
		// Where a sheet listens for it.
		const around = vi.fn();
		document.addEventListener('keydown', around);
		onTestFinished(() => document.removeEventListener('keydown', around));
		await user.keyboard('{Escape}');
		expect((field() as HTMLInputElement).value).toBe('');
		expect(around).not.toHaveBeenCalled();
		await user.keyboard('{Escape}');
		expect(around).toHaveBeenCalledOnce();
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

	it('leaves the key F to an open dialog and its lists', async () => {
		const user = userEvent.setup();
		panel();
		const more = await dialog(user, m.facet_conditions());
		const done = within(more).getByRole('button', { name: m.facet_done() });
		done.focus();
		await user.keyboard('f');
		// Not into the search behind the dialog.
		expect(document.activeElement).toBe(done);
	});

	it('takes no keydown without a key for its own', () => {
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
