/** Identifiers of contacts as the contact dialog edits them, and of persons as the profile
 * does. */
import { ApiError } from '#lib/api/problem.ts';
import type { components } from '#lib/api/schema.ts';
import { type Capability, type FactKind, factKinds } from '#lib/fact-kinds.svelte.ts';
import { listLocale } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';

/** The longest value of an identifier the API takes (`tests/api-limits.test.ts`). */
export const IDENTIFIER_VALUE_MAX = 200;

export type IdentifierIn = components['schemas']['IdentifierIn'];
export type IdentifierOut = components['schemas']['IdentifierOut'];
export type ContactNumberIn = components['schemas']['ContactNumberIn'];
export type ContactNumberOut = components['schemas']['ContactNumberOut'];
export type IdentifierKind = IdentifierIn['kind'];
export type IdentifierSource = IdentifierOut['source'];

/** The kinds with `capability` and what else `test` asks of them, in the catalog's order. */
function having(test: (kind: FactKind) => boolean): IdentifierKind[] {
	return factKinds.list.filter(test).map((item) => item.kind);
}

const can = (kind: FactKind, capability: Capability) => kind.capabilities.includes(capability);

/** The kinds of a contact's identifiers: those that tell more than the contact (the rest are
 * numbers of the document). */
export function identifierKinds(): IdentifierKind[] {
	return having((kind) => can(kind, 'identifies_contact'));
}

/** The kinds of a person's own identifiers (a user's profile). */
export function personKinds(): IdentifierKind[] {
	return having((kind) => kind.person);
}

/** The kinds that are a person's alone: only admins see, add, filter and write rules on them. */
export function personOnlyKinds(): IdentifierKind[] {
	return having((kind) => kind.person_only);
}

/** The kinds of a contact's identifiers that may name the user they belong to. */
export function namingKinds(): IdentifierKind[] {
	return having((kind) => can(kind, 'identifies_contact') && kind.names_user);
}

/** The kinds of a document's numbers that are no contact's identifier nor a person's alone:
 * invoice, order and file reference numbers, and those that only tell the contact or a
 * contract (IBAN, meter number, licence plate). */
export function numberKinds(): IdentifierKind[] {
	return having((kind) => !can(kind, 'identifies_contact') && !kind.person_only);
}

/** The kinds `kinds` by their labels, as the alphabet orders them in the UI's language. */
export function byLabel(kinds: readonly IdentifierKind[]): IdentifierKind[] {
	const collator = new Intl.Collator(listLocale(), { sensitivity: 'base' });
	return [...kinds].sort((a, b) => collator.compare(kindLabel(a), kindLabel(b)));
}

/** The kinds a person chooses a fact's from (adding one, the filter, a rule): every kind by its
 * label; for admins (`persons`) a person's kinds below, as a group of their own, also by their
 * labels. `keep`: a kind chosen already stays offered (a rule an admin wrote). */
export function kindOptions(
	persons: boolean,
	keep: string | null = null
): { value: string; label: string; group?: string }[] {
	const own = new Set<string>(personOnlyKinds());
	const shared = factKinds.list.map((item) => item.kind).filter((kind) => !own.has(kind));
	const theirs = personOnlyKinds().filter((kind) => persons || kind === keep);
	const unknown = keep !== null && !isKind(keep) ? [{ value: keep, label: keep }] : [];
	return [
		...byLabel(shared).map((kind) => ({ value: kind, label: kindLabel(kind) })),
		...unknown,
		...byLabel(theirs).map((kind) => ({
			value: kind,
			label: kindLabel(kind),
			group: m.identifier_kinds_of_person()
		}))
	];
}

/** The label of a kind as the log or a candidate names it; a kind this UI does not know stays
 * as written. */
export function labelOfKind(kind: string): string {
	return isKind(kind) ? kindLabel(kind) : kind;
}

const KIND_LABELS: Record<IdentifierKind, () => string> = {
	iban: m.identifier_kind_iban,
	customer_number: m.identifier_kind_customer_number,
	personnel_number: m.identifier_kind_personnel_number,
	email_domain: m.identifier_kind_email_domain,
	tax_id: m.identifier_kind_tax_id,
	social_security_number: m.identifier_kind_social_security_number,
	health_insurance_number: m.identifier_kind_health_insurance_number,
	email_address: m.identifier_kind_email_address,
	contract_number: m.identifier_kind_contract_number,
	meter_number: m.identifier_kind_meter_number,
	license_plate: m.identifier_kind_license_plate,
	invoice_number: m.identifier_kind_invoice_number,
	order_number: m.identifier_kind_order_number,
	file_reference: m.identifier_kind_file_reference,
	letter_date: m.identifier_kind_letter_date,
	child_benefit_number: m.identifier_kind_child_benefit_number
};

export function kindLabel(kind: IdentifierKind): string {
	return KIND_LABELS[kind]();
}

/** Whether `kind` is a kind of fact this UI knows: what the table itself holds, so `valueOf` or
 * `__proto__` from a link is none. */
export function isKind(kind: string): kind is IdentifierKind {
	return Object.hasOwn(KIND_LABELS, kind);
}

/** An identifier's value as it is printed: an IBAN in groups of four, other values as they are
 * kept. Wherever one is shown; an input holds it as kept. */
export function printed(kind: string, value: string): string {
	return kind === 'iban' ? value.replace(/\s+/g, '').replace(/(.{4})(?=.)/g, '$1 ') : value;
}

/** One row of the editor; `key` keeps a row apart while its value is typed. `topic_id`: the
 * contact's topic it points to (empty: none); `user_id`: the user a customer, contract or
 * personnel number belongs to (empty: none); `contact_id`: the contact of a user's number (the
 * profile; empty: none chosen yet). */
export interface IdentifierRow {
	key: number;
	kind: IdentifierKind;
	value: string;
	source: IdentifierSource;
	topic_id: string;
	user_id: string;
	contact_id: string;
}

let next = 0;

export function row(
	kind: IdentifierKind = 'iban',
	value = '',
	source: IdentifierSource = 'manual',
	topic_id: string | null = null,
	user_id: string | null = null,
	contact_id: string | null = null
): IdentifierRow {
	return {
		key: next++,
		kind,
		value,
		source,
		topic_id: topic_id ?? '',
		user_id: user_id ?? '',
		contact_id: contact_id ?? ''
	};
}

export function rowsOf(
	identifiers:
		| readonly (Pick<IdentifierOut, 'kind' | 'value'> &
				Partial<IdentifierOut> &
				Partial<Pick<ContactNumberOut, 'contact_id'>>)[]
		| undefined
): IdentifierRow[] {
	return (identifiers ?? []).map((item) =>
		row(
			item.kind,
			item.value,
			item.source ?? 'manual',
			item.topic_id,
			item.user_id,
			item.contact_id
		)
	);
}

/** What a profile sends of the user's numbers at contacts: those entered by hand (a learned one
 * taken over among them), each with its topic if its contact enables it (`topicsOf`), and the
 * learned ones declined; learned ones left alone stay. Rows without contact or value are left
 * out. */
export function numbersOf(
	rows: readonly IdentifierRow[],
	topicsOf: (contact: string) => readonly string[]
): { numbers: ContactNumberIn[]; declined_numbers: ContactNumberIn[] } {
	const filled = rows.filter((item) => item.value.trim() !== '' && item.contact_id !== '');
	const number = (item: IdentifierRow): ContactNumberIn => ({
		contact_id: item.contact_id,
		kind: item.kind,
		value: item.value.trim()
	});
	return {
		numbers: filled
			.filter((item) => item.source === 'manual')
			.map((item) =>
				item.topic_id !== '' && topicsOf(item.contact_id).includes(item.topic_id)
					? { ...number(item), topic_id: item.topic_id }
					: number(item)
			),
		declined_numbers: filled.filter((item) => item.source === 'rejected').map(number)
	};
}

/** What a change sends: the identifiers entered by hand (a learned one taken over among them),
 * each with its topic if it is one of `topics` (those the contact enables), and the rejected
 * ones; learned ones stay as they are. Empty rows are left out. */
export function changesOf(
	rows: readonly IdentifierRow[],
	topics?: readonly string[]
): {
	identifiers: IdentifierIn[];
	rejected_identifiers: IdentifierIn[];
} {
	const filled = rows.filter((item) => item.value.trim() !== '');
	const topicOf = (item: IdentifierRow) =>
		item.topic_id !== '' && (topics === undefined || topics.includes(item.topic_id))
			? { topic_id: item.topic_id }
			: {};
	const userOf = (item: IdentifierRow) =>
		item.user_id !== '' && namingKinds().includes(item.kind) ? { user_id: item.user_id } : {};
	return {
		identifiers: filled
			.filter((item) => item.source === 'manual')
			.map((item) => ({
				kind: item.kind,
				value: item.value.trim(),
				...topicOf(item),
				...userOf(item)
			})),
		rejected_identifiers: filled
			.filter((item) => item.source === 'rejected')
			.map((item) => ({ kind: item.kind, value: item.value.trim() }))
	};
}

/**
 * The row a refused change failed on: the identifier the problem's reason names
 * (`params.value`), or, for an error without a code, the row whose value its detail quotes.
 * Values compare without spaces and case: an IBAN as typed, the API's as stored.
 */
export function refusedRow(
	error: unknown,
	rows: readonly IdentifierRow[]
): IdentifierRow | undefined {
	if (!(error instanceof ApiError)) return undefined;
	const filled = rows.filter((item) => item.value.trim() !== '');
	const value = error.problem?.reason?.params.value;
	if (typeof value === 'string') {
		const plain = (text: string) => text.replace(/\s+/g, '').toLowerCase();
		return filled.find((item) => plain(item.value) === plain(value));
	}
	const detail = error.problem?.detail ?? '';
	return filled.find((item) => detail.includes(`'${item.value.trim()}'`));
}
