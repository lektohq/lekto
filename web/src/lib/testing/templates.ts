/** Builders for tests of templates: the preview the API answers, a field Lekto computes. */
import type { components } from '#lib/api/schema.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import type { Route, Routes } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';

type Preview = components['schemas']['TemplatePreviewOut'];

/** The preview of a template that names nothing and was not rendered: no document to try. */
export function previewOf(changes: Partial<Preview> = {}): Preview {
	return {
		used: [],
		rendered: null,
		missing: null,
		error: null,
		error_reason: null,
		values: null,
		read: null,
		unreadable: false,
		undated: false,
		...changes
	};
}

/** What a field for a template asks the API: the preview (`answer`: what it says, or a route of
 * its own), and the newest document to try it on, `newest` (null: there is none). */
export function previewRoutes(
	answer: Partial<Preview> | Route = {},
	newest: { id: string; title: string } | null = null
): Routes {
	return {
		'POST /api/v1/templates/preview':
			typeof answer === 'function' ? answer : () => previewOf(answer),
		'GET /api/v1/documents': () => ({ items: newest ? [newest] : [], next_cursor: null })
	};
}

/** The id of `payableBy`. */
export const PAYABLE_BY = '0199a6c4-0000-7000-8000-0000000000f9';

/** The field "Zahlbar bis", which Lekto computes: two weeks after the date of the document. */
export function payableBy(changes: Partial<FieldDefinition> = {}): FieldDefinition {
	return fieldOf({
		id: PAYABLE_BY,
		name: 'Zahlbar bis',
		key: 'zahlbar_bis',
		data_type: 'date',
		assignment: 'template',
		template: "{{ document_date | shift: '14 days' }}",
		...changes
	});
}

/** The preview of `payableBy` for a document of 12 March 2026. */
export const PAYABLE_PREVIEW = previewOf({
	used: ['document_date'],
	rendered: '2026-03-26',
	read: '2026-03-26',
	values: { document_date: '12.03.2026' }
});
