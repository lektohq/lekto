import { describe, expect, it } from 'vitest';
import { initialValue, readAnew, type BasicField } from './review.ts';
import type { components } from '#lib/api/schema.ts';
import { openCheck } from '#lib/testing/documents.ts';

type Document = components['schemas']['DocumentDetails'];

const document = {
	space_id: 'd1',
	contact_id: null,
	document_type_id: 'type-old',
	document_date: null,
	tag_ids: [],
	fields: {}
} as unknown as Document;

const check = (field: string, suggestion: unknown) => openCheck(field, null, { suggestion });

const fields = [{ id: 'a1', name: 'Due', data_type: 'date', choices: [] }] as never;

describe('review decisions', () => {
	/** For each kind of field: the check, what the document holds (empty and filled), what was
	 * suggested, and what the form then starts with. */
	const kinds: Record<
		BasicField | 'field:a1',
		{ filled: Partial<Document>; suggested: unknown; kept: unknown; empty: unknown }
	> = {
		contact: { filled: { contact_id: 'c-old' }, suggested: 'c-new', kept: 'c-old', empty: '' },
		topic: { filled: { topic_id: 'p-old' }, suggested: 'p-new', kept: 'p-old', empty: '' },
		document_type: {
			filled: { document_type_id: 'type-old' },
			suggested: 'type-new',
			kept: 'type-old',
			empty: ''
		},
		document_date: {
			filled: { document_date: '2025-01-02' },
			suggested: '2026-03-31',
			kept: '2025-01-02',
			empty: ''
		},
		tags: { filled: { tag_ids: ['t-old'] }, suggested: ['t-new'], kept: ['t-old'], empty: [] },
		'field:a1': {
			filled: { fields: { a1: '2025-01-02' } },
			suggested: '2026-03-31',
			kept: '2025-01-02',
			empty: ''
		}
	};

	it.each(Object.entries(kinds))(
		'starts %s from the document, else the suggestion, else empty',
		(field, { filled, suggested, kept, empty }) => {
			const unfilled = { ...document, document_type_id: null };
			const of = (held: Document, suggestion: unknown) =>
				initialValue(check(field, suggestion), held, fields);
			expect(of({ ...unfilled, ...filled }, suggested)).toEqual(kept);
			expect(of(unfilled, suggested)).toEqual(suggested);
			expect(of(unfilled, null)).toEqual(empty);
		}
	);

	it('names what a new version reads where it differs from the confirmed value', () => {
		const differs = (suggestion: unknown) =>
			openCheck('contact', null, {
				suggestion,
				reasons: [{ code: 'new_version_differs', params: {} }]
			});
		expect(readAnew(differs('c2'))).toBe('c2');
		expect(readAnew(differs(null))).toBeNull();
		expect(readAnew(check('contact', 'c2'))).toBeNull();
	});
});
