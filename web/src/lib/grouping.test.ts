import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { groupDocuments, type Grouped } from './grouping.ts';
import { lookupOf } from '#lib/testing/master-data.ts';

const TODAY = '2026-10-20';

type Doc = Grouped & { id: string };

function doc(id: string, parts: Partial<Doc> = {}): Doc {
	return { id, created_at: '2026-10-01T10:00:00Z', document_date: null, ...parts };
}

const lookup = lookupOf({
	documentTypes: [
		{ id: 't1', name: 'Rechnung' },
		{ id: 't2', name: 'Brief' }
	],
	contacts: [{ id: 'c1', name: 'Stadtwerke' }]
});

function grouped(
	items: Doc[],
	grouping: Parameters<typeof groupDocuments>[1],
	sort = '-document_date'
) {
	return groupDocuments(items, grouping, (item) => item, {
		sort: sort as never,
		dueField: 'due',
		today: TODAY,
		lookup
	}).map((group) => [group.label, group.tone, group.items.map((item) => item.id)]);
}

describe('grouping the documents', () => {
	it('without a lens by month while sorted by a date, not while sorted by title', () => {
		const items = [
			doc('a', { document_date: '2026-10-02' }),
			doc('b', { document_date: '2026-09-30' })
		];
		expect(grouped(items, 'sort').map(([label]) => label)).toHaveLength(2);
		expect(grouped(items, 'sort', 'title')).toEqual([[null, null, ['a', 'b']]]);
	});

	it('by how soon the deadline is due: overdue, soon, later, none', () => {
		const items = [
			doc('later', { fields: { due: '2026-12-01' } }),
			doc('none'),
			doc('soon', { fields: { due: '2026-10-22' } }),
			doc('overdue', { fields: { due: '2026-10-01' } })
		];
		expect(grouped(items, 'due')).toEqual([
			[m.lens_group_overdue(), 'overdue', ['overdue']],
			[m.lens_group_soon({ days: '7' }), 'soon', ['soon']],
			[m.lens_group_later(), null, ['later']],
			[m.lens_group_no_due(), null, ['none']]
		]);
	});

	it('shows no id while the names load', () => {
		const items = [doc('x', { document_type_id: 't1' }), doc('y', { contact_id: 'c1' })];
		const context = { sort: '-document_date' as never, dueField: null, today: TODAY, lookup: null };
		const labels = (grouping: Parameters<typeof groupDocuments>[1]) =>
			groupDocuments(items, grouping, (item) => item, context).map((group) => group.label);
		expect(labels('document_type')).toEqual(['…', m.lens_group_no_type()]);
		expect(labels('contact')).toEqual(['…', m.lens_group_no_contact()]);
	});

	it('not at all in a lens that groups by nothing, a single document as many', () => {
		expect(grouped([doc('a')], 'none')).toEqual([[null, null, ['a']]]);
		expect(grouped([], 'none')).toEqual([]);
	});

	it('keeps a type the list does not know apart from none', () => {
		expect(grouped([doc('x', { document_type_id: 't9' }), doc('y')], 'document_type')).toEqual([
			['t9', null, ['x']],
			[m.lens_group_no_type(), null, ['y']]
		]);
	});

	it('by type or contact by name, those without one last, in the order of the list', () => {
		const items = [
			doc('x', { document_type_id: 't1' }),
			doc('y'),
			doc('z', { document_type_id: 't2', contact_id: 'c1' }),
			doc('w', { document_type_id: 't1' })
		];
		expect(grouped(items, 'document_type')).toEqual([
			['Brief', null, ['z']],
			['Rechnung', null, ['x', 'w']],
			[m.lens_group_no_type(), null, ['y']]
		]);
		expect(grouped(items, 'contact').map(([label]) => label)).toEqual([
			'Stadtwerke',
			m.lens_group_no_contact()
		]);
	});

	it('in a lens by the month of the document date whatever the sort, newest first', () => {
		const items = [
			doc('sep', { document_date: '2026-09-30' }),
			doc('none'),
			doc('oct', { document_date: '2026-10-02' }),
			doc('sep2', { document_date: '2026-09-01' })
		];
		const groups = grouped(items, 'month', 'title');
		expect(groups.map(([, , ids]) => ids)).toEqual([['oct'], ['sep', 'sep2'], ['none']]);
		expect(groups.at(-1)?.[0]).toBe(m.documents_no_date());
	});
});
