/**
 * The fields the tests of their list (`FieldsPanel`) and of their editor (`FieldDialog`) share,
 * and the API that keeps them.
 */
import { noContent, type Routes } from '#lib/testing/api.ts';
import { documentTypeOf, fieldOf } from '#lib/testing/master-data.ts';

export const INVOICE = '0199a6c4-0000-7000-8000-0000000000e1';
export const REMINDER = '0199a6c4-0000-7000-8000-0000000000e2';

/** The number of an invoice, which a reminder may name too. */
export const NUMBER = fieldOf({
	id: 'f1',
	name: 'Rechnungsnummer',
	key: 'rechnungsnummer',
	document_type_ids: [INVOICE, REMINDER],
	required_document_type_ids: [INVOICE],
	description: 'Die Nummer, unter der die Rechnung geführt wird'
});
/** The amount of an invoice, after the other fields. */
export const AMOUNT = fieldOf({
	id: 'f2',
	name: 'Betrag',
	key: 'betrag',
	data_type: 'amount',
	document_type_ids: [INVOICE],
	position: 5
});
export const FIELDS = [NUMBER, AMOUNT];

/** What the API says of the values read for a field: none yet, so its editor has no tab
 * "Werte". */
export const noValues = () => ({ since: '2026-09-08T00:00:00Z', counts: {}, latest: [] });

/** The API of the fields: `FIELDS`, their two types, making, changing and deleting one; `more`
 * before these. */
export function fieldRoutes(more: Routes = {}): Routes {
	return {
		'GET /api/v1/fields': () => FIELDS,
		'GET /api/v1/document-types': () => [
			documentTypeOf({ id: INVOICE, name: 'Rechnung', document_count: 3 }),
			documentTypeOf({ id: REMINDER, name: 'Mahnung', document_count: 9 })
		],
		// Saving answers with what was saved.
		'POST /api/v1/fields': () => ({ ...NUMBER, id: 'f3' }),
		'PATCH /api/v1/fields/f1': () => NUMBER,
		'PATCH /api/v1/fields/f2': () => AMOUNT,
		'DELETE /api/v1/fields/f1': () => noContent(),
		'GET /api/v1/fields/f1/values': noValues,
		'GET /api/v1/fields/f2/values': noValues,
		...more
	};
}
