import { describe, expect, it } from 'vitest';
import { initialValue, readAnew } from './review.ts';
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
	it('starts from the document, then the suggestion', () => {
		expect(initialValue(check('contact', 'c1'), document, fields)).toBe('c1');
		expect(initialValue(check('document_type', 'type-new'), document, fields)).toBe('type-old');
		expect(initialValue(check('tags', ['t1']), document, fields)).toEqual(['t1']);
		expect(initialValue(check('field:a1', '2026-03-31'), document, fields)).toBe('2026-03-31');
		expect(initialValue(check('document_date', null), document, fields)).toBe('');
	});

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
