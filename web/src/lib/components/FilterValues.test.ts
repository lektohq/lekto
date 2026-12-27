import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { rows } from '#lib/testing/filter-bar.ts';
import FilterValues, { type FilterValue } from './FilterValues.svelte';

// The values of one kind as the dialog of a row lists them; the cases of the picker before it
// (`FacetPicker`) that the filter bar must keep.

const contact = (id: string, name: string, count: number | null): FilterValue => ({
	id,
	label: name,
	count,
	avatar: { contact: { name } }
});

function values(items: FilterValue[], selected: string[] = [], excluded: string[] = []) {
	const onstep = vi.fn<(id: string) => void>();
	const { unmount } = render(FilterValues, {
		items,
		selected,
		excluded,
		onstep,
		label: m.facet_contacts(),
		searchLabel: m.facet_search_contacts(),
		folded: {
			count: (count) =>
				count === 1
					? m.facet_more_contacts_one()
					: m.facet_more_contacts({ count: formatNumber(count) }),
			hint: m.facet_folded_hint()
		}
	});
	return { onstep, unmount, list: screen.getByRole('group', { name: m.facet_contacts() }) };
}

describe('FilterValues', () => {
	it('sorts a name with an umlaut under its plain letter, in the order of the language', () => {
		const { list } = values([
			contact('c4', 'Bäckerei Muster', 1),
			contact('c3', 'Auto Muster', 1),
			contact('c2', 'Ärztekammer Muster', 1),
			contact('c1', 'Apotheke Muster', 1)
		]);
		expect(rows(list)).toEqual([
			'AM Apotheke Muster 1',
			'ÄM Ärztekammer Muster 1',
			'AM Auto Muster 1',
			'BM Bäckerei Muster 1'
		]);
	});

	it('shows two values of one name, each to choose', async () => {
		const user = userEvent.setup();
		const { onstep, list } = values([
			contact('c1', 'Muster Bank', 2),
			contact('c2', 'Muster Bank', 1)
		]);
		const boxes = within(list).getAllByRole('checkbox', { name: /Muster Bank/ });
		expect(boxes).toHaveLength(2);
		await user.click(boxes[1]);
		expect(onstep).toHaveBeenLastCalledWith('c2');
	});

	it('keeps a chosen value without documents in view, and folds nothing without counts', () => {
		const counted = values([contact('c1', 'Muster Bank', 3), contact('c2', 'Jane Doe', 0)], ['c2']);
		expect(rows(counted.list)).toEqual(['JD Jane Doe 0', 'MB Muster Bank 3']);
		counted.unmount();
		const uncounted = values([contact('c1', 'Muster Bank', null), contact('c2', 'Jane Doe', null)]);
		expect(rows(uncounted.list)).toEqual(['JD Jane Doe', 'MB Muster Bank']);
		expect(within(uncounted.list).queryByRole('button')).toBeNull();
	});

	it('puts the values chosen first, then the rest, each most first', () => {
		const { list } = values(
			[
				contact('c1', 'Muster Bank', 10),
				contact('c2', 'Muster Versicherung', 5),
				contact('c3', 'Jane Doe', 3),
				contact('c4', 'John Doe', 0),
				contact('c5', 'Muster Schule', 0)
			],
			['c4', 'c3']
		);
		expect(rows(list)).toEqual([
			'JD Jane Doe 3',
			'JD John Doe 0',
			'MB Muster Bank 10',
			'MV Muster Versicherung 5'
		]);
	});

	it('puts a value left out among the first', () => {
		const { list } = values(
			[contact('c1', 'Muster Bank', 10), contact('c2', 'Jane Doe', 3)],
			[],
			['c2']
		);
		expect(rows(list).map((row) => row?.includes('Jane Doe'))).toEqual([true, false]);
	});

	it('moves no row while it stands, whatever is chosen or let go', async () => {
		const items = [
			contact('c1', 'Muster Bank', 10),
			contact('c2', 'Muster Versicherung', 5),
			contact('c3', 'Jane Doe', 0),
			contact('c4', 'Muster Schule', 0)
		];
		const props = {
			items,
			selected: ['c3'],
			excluded: [],
			onstep: () => {},
			label: m.facet_contacts(),
			searchLabel: m.facet_search_contacts(),
			folded: { count: () => m.facet_more_contacts_one(), hint: m.facet_folded_hint() }
		};
		const { rerender } = render(FilterValues, props);
		const list = screen.getByRole('group', { name: m.facet_contacts() });
		const before = ['JD Jane Doe 0', 'MB Muster Bank 10', 'MV Muster Versicherung 5'];
		expect(rows(list)).toEqual(before);
		// Let go of the one without documents, choose another and one of the folded ones.
		await rerender({ ...props, selected: ['c2', 'c4'] });
		expect(rows(list)).toEqual(before);
	});

	it('finds a folded value by every word of its name, its search only from six', async () => {
		const user = userEvent.setup();
		const many = ['Nord', 'Süd', 'Ost', 'West', 'Mitte'].map((name, index) =>
			contact(`c${index}`, `${name} Muster`, 5 - index)
		);
		const few = values(many);
		expect(screen.queryByLabelText(m.facet_search_contacts())).toBeNull();
		few.unmount();
		const { list } = values([...many, contact('c9', 'Muster Versicherung Nord', 0)]);
		expect(rows(list)).not.toContain('MN Muster Versicherung Nord 0');
		await user.type(screen.getByLabelText(m.facet_search_contacts()), 'nord muster');
		expect(rows(list)).toEqual(['NM Nord Muster 5', 'MN Muster Versicherung Nord 0']);
	});
});
