/** The facts of a document as the API answers with them. */
import type { components } from '#lib/api/schema.ts';

type Schemas = components['schemas'];
type Facts = Schemas['FactsOut'];
type FoundIdentifier = Schemas['FoundIdentifierOut'];
type DocumentNumber = Schemas['DocumentNumberOut'];

/** The facts of a document that names none, its codes read. */
export function factsOf(changes: Partial<Facts> = {}): Required<Facts> {
	return {
		contact_id: null,
		editable: false,
		named: [],
		identifiers: [],
		codes: [],
		numbers: [],
		decided: [],
		persons: [],
		...changes
	};
}

/** An identifier found by a pattern in the text, kept, of no contact. */
export function foundOf(
	kind: FoundIdentifier['kind'],
	value: string,
	changes: Partial<FoundIdentifier> = {}
): Required<FoundIdentifier> {
	return {
		kind,
		value,
		contact_id: null,
		topic_id: null,
		in_text: true,
		in_code: false,
		spans: [],
		origins: ['pattern'],
		state: 'found',
		kept: true,
		rejected_at: null,
		holder: null,
		other_contacts: 0,
		other_contact_ids: null,
		...changes
	};
}

/** A number of the document itself, found by a pattern and written as it is. */
export function numberOf(
	kind: DocumentNumber['kind'],
	value: string,
	changes: Partial<DocumentNumber> = {}
): Required<DocumentNumber> {
	return {
		kind,
		value,
		written: value,
		origins: ['pattern'],
		state: 'found',
		spans: [],
		holder: null,
		...changes
	};
}
