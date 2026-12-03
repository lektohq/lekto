import { describe, expect, it } from 'vitest';
import type { KindValue } from '#lib/filter-values.ts';
import { NO_FILTERS } from '#lib/filters.ts';
import { contactOf, documentTypeOf, tagOf } from '#lib/testing/master-data.ts';
import { suggestionsOf } from './suggestions.ts';

function counted<T extends { id: string; name: string }>(value: T, count: number | null) {
	return { id: value.id, label: value.name, count, value } satisfies KindValue<T>;
}

const contacts = [
	counted(contactOf({ id: 'c1', name: 'Muster Bank' }), 6),
	counted(contactOf({ id: 'c2', name: 'Muster Versicherung' }), 4),
	counted(contactOf({ id: 'c3', name: 'Muster Bäckerei' }), 3),
	counted(contactOf({ id: 'c4', name: 'Jane Doe' }), 10)
];
const types = [
	counted(documentTypeOf({ id: 'k1', name: 'Rechnung', icon: 'receipt' }), 5),
	counted(documentTypeOf({ id: 'k2', name: 'Brief' }), 0)
];
const topics = [
	counted(tagOf({ id: 'p1', name: 'Wohnung', scope: 'topic' }), 7),
	counted(tagOf({ id: 'p2', name: 'Auto', scope: 'topic' }), 2)
];
const tags = [
	counted(tagOf({ id: 't1', name: 'Steuer' }), 8),
	counted(tagOf({ id: 't2', name: 'Lohn' }), 1)
];
const values = { contacts, types, topics, tags };
const keys = (found: { key: string }[]) => found.map((suggestion) => suggestion.key);

describe('suggestionsOf (WF-10)', () => {
	it('suggests the four with most of two contacts, two types, one topic and two tags', () => {
		const found = suggestionsOf(NO_FILTERS, 10, values);
		// Jane Doe holds all ten: choosing her narrows nothing.
		expect(keys(found)).toEqual(['tag:t1', 'topic:p1', 'contact:c1', 'type:k1']);
		expect(found[0]).toMatchObject({ label: 'Steuer', count: 8, take: { tags: ['t1'] } });
		expect(found[0].tag?.id).toBe('t1');
		expect(found[0].look).toBe('tag');
		expect(found[1].look).toBe('topic');
		expect(found[2].contact?.name).toBe('Muster Bank');
		expect(found[3]).toMatchObject({ icon: 'receipt', take: { types: ['k1'] } });
	});

	it('suggests no value of a kind where one is chosen, but a further tag', () => {
		const filters = { ...NO_FILTERS, contacts: ['c1'], topics: ['p2'], tags: ['t1'] };
		const found = suggestionsOf(filters, 10, values);
		expect(keys(found)).toEqual(['type:k1', 'tag:t2']);
		expect(found[1].take).toEqual({ tags: ['t1', 't2'] });
	});

	it('suggests nothing that holds none or all of the choice, nor without counts', () => {
		const none = (count: number | null) => ({
			contacts: contacts.map((value) => ({ ...value, count })),
			types: types.map((value) => ({ ...value, count })),
			topics: topics.map((value) => ({ ...value, count })),
			tags: tags.map((value) => ({ ...value, count }))
		});
		expect(suggestionsOf(NO_FILTERS, 10, none(0))).toEqual([]);
		expect(suggestionsOf(NO_FILTERS, 10, none(10))).toEqual([]);
		expect(suggestionsOf(NO_FILTERS, 10, none(null))).toEqual([]);
	});

	it('takes the second contact and type where they hold more than the rest', () => {
		const found = suggestionsOf(NO_FILTERS, 100, {
			contacts,
			types: [counted(documentTypeOf({ id: 'k1', name: 'Rechnung' }), 50)],
			topics: [],
			tags: []
		});
		expect(keys(found)).toEqual(['type:k1', 'contact:c4', 'contact:c1']);
	});
});
