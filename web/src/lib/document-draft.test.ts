import { describe, expect, it } from 'vitest';
import { documentOf, openCheck } from '#lib/testing/documents.ts';
import { fieldOf, lookupOf } from '#lib/testing/master-data.ts';
import { draftKeys, draftValue, sameIn, startDraft, storedDraft } from './document-draft.ts';

const lookup = lookupOf({
	contacts: [
		{ id: 'bank', topic_ids: ['work'] },
		{ id: 'energy', topic_ids: ['home'] }
	],
	fields: [
		{ id: 'note' },
		{ id: 'total', data_type: 'amount' },
		{ id: 'due', data_type: 'text', assignment: 'template' }
	]
});
const { fields } = lookup;

describe('the draft of a document', () => {
	it('holds the stored state, and nothing of a field Lekto computes', () => {
		const draft = storedDraft(
			documentOf({
				contact_id: 'bank',
				tag_ids: ['t1'],
				fields: { note: 'da', due: '2026-04-01' }
			}),
			fields
		);
		expect(draft).toMatchObject({ contact: 'bank', topic: '', tags: ['t1'], 'field:note': 'da' });
		expect(draftKeys(draft)).not.toContain('field:due');
	});

	it('starts with what the open checks suggest, and the filing chosen', () => {
		const start = startDraft(
			documentOf({ topic_id: 'home' }),
			lookup,
			[
				openCheck('contact', '', { suggestion: 'bank' }),
				openCheck('field:note', '', { suggestion: 'gelesen' }),
				openCheck('field:due', '', { suggestion: '2026-04-01' })
			],
			'space-2'
		);
		expect(start).toMatchObject({ contact: 'bank', 'field:note': 'gelesen', space: 'space-2' });
		// The contact suggested does not enable the topic: it goes, as the API clears it.
		expect(start.topic).toBe('');
		expect(draftKeys(start)).not.toContain('field:due');
	});

	it('gives a value as the API has it, however the input holds it', () => {
		const draft = storedDraft(
			documentOf({ title: ' Strom ', fields: { total: { amount: '12.50', currency: 'EUR' } } }),
			fields
		);
		expect(draftValue(draft, 'title', fields)).toBe('Strom');
		expect(draftValue(draft, 'document_date', fields)).toBeNull();
		expect(draftValue(draft, 'tags', fields)).toEqual([]);
		expect(draftValue(draft, 'field:total', fields)).toEqual({ amount: '12.50', currency: 'EUR' });
		expect(draftValue(draft, 'field:gone', fields)).toBeNull();
	});

	it('compares values, not how they are written', () => {
		const one = storedDraft(documentOf({ tag_ids: ['a', 'b'] }), [fieldOf({ id: 'note' })]);
		const other = { ...one, title: `${one.title} `, tags: ['b', 'a'], contact: 'bank' };
		expect(sameIn('title', one, other, fields)).toBe(true);
		expect(sameIn('tags', one, other, fields)).toBe(true);
		expect(sameIn('contact', one, other, fields)).toBe(false);
	});
});
