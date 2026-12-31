import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { dialog, panel, rows } from '#lib/testing/filter-bar.ts';
import { left } from '#lib/testing/layers.ts';
import FilterDialog from './FilterDialog.svelte';

// The dialog of a row of the filter bar, and on a phone its sheet; the cases of the picker
// before it (`FacetPicker`) that the filter bar must keep.

const children = createRawSnippet(() => ({
	render: () => '<input type="search" aria-label="Muster durchsuchen" />'
}));

afterEach(() => phone.override(null));

function filterDialog(props: { count?: number | null; onclear?: () => void } = {}) {
	return render(FilterDialog, {
		open: true,
		title: m.facet_contact(),
		count: null,
		children,
		...props
	});
}

describe('FilterDialog', () => {
	it('says how many documents the choice leaves, and nothing while unknown', async () => {
		const shown = filterDialog({ count: 12345 });
		const head = await screen.findByRole('dialog', { name: m.facet_contact() });
		expect(
			within(head).getByText(m.filter_dialog_count({ count: formatNumber(12345) }))
		).toBeTruthy();
		await shown.rerender({ count: null });
		expect(
			within(head).queryByText(m.filter_dialog_count({ count: formatNumber(12345) }))
		).toBeNull();
		await shown.rerender({ count: 0 });
		expect(within(head).getByText(m.filter_dialog_count({ count: '0' }))).toBeTruthy();
	});

	it('clears the choice of its kind only while one stands, and closes with "Done"', async () => {
		const user = userEvent.setup();
		const onclear = vi.fn();
		const shown = filterDialog();
		const box = await screen.findByRole('dialog', { name: m.facet_contact() });
		const clear = within(box).getByRole('button', { name: m.filter_dialog_clear() });
		expect((clear as HTMLButtonElement).disabled).toBe(true);
		await shown.rerender({ onclear });
		await user.click(clear);
		expect(onclear).toHaveBeenCalledOnce();
		await user.click(within(box).getByRole('button', { name: m.facet_done() }));
		await left('dialog');
	});

	it('is a sheet from the bottom on a phone, "Done" in its head, no field in focus', async () => {
		phone.override(true);
		filterDialog({ count: 3, onclear: vi.fn() });
		const sheet = await screen.findByRole('dialog', { name: m.facet_contact() });
		expect(sheet.getAttribute('data-side')).toBe('bottom');
		// The keyboard waits for a tap: the search does not take the focus.
		expect(document.activeElement).not.toBe(within(sheet).getByRole('searchbox'));
		const done = within(sheet).getByRole('button', { name: m.facet_done() });
		const clear = within(sheet).getByRole('button', { name: m.filter_dialog_clear() });
		// The way out before the list, the clearing after it.
		expect(done.compareDocumentPosition(within(sheet).getByRole('searchbox'))).toBe(
			Node.DOCUMENT_POSITION_FOLLOWING
		);
		expect(clear.compareDocumentPosition(within(sheet).getByRole('searchbox'))).toBe(
			Node.DOCUMENT_POSITION_PRECEDING
		);
	});

	it.each([
		['a dialog', false],
		['a sheet', true]
	])('forgets the search of its values when closed with "Done", as %s', async (_, onPhone) => {
		phone.override(onPhone);
		const user = userEvent.setup();
		panel();
		const contacts = await dialog(user, m.facet_contact());
		await user.type(within(contacts).getByLabelText(m.facet_search_contacts()), 'nord');
		await user.click(within(contacts).getByRole('button', { name: m.facet_done() }));
		await left('dialog');
		const again = await dialog(user, m.facet_contact());
		const search = within(again).getByLabelText(m.facet_search_contacts()) as HTMLInputElement;
		expect(search.value).toBe('');
		expect(rows(within(again).getByRole('group', { name: m.facet_contacts() }))).toHaveLength(7);
	});
});
