import { describe, expect, it } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import { type ProblemParts, refusal } from '#lib/testing/api.ts';
import openapi from '../../openapi.json';
import {
	changesOf,
	identifierKinds,
	isKind,
	kindLabel,
	kindOptions,
	namingKinds,
	numbersOf,
	personKinds,
	personOnlyKinds,
	printed,
	refusedRow,
	rowsOf
} from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';

const stored = [
	{ kind: 'iban', value: 'DE89370400440532013000', source: 'manual', topic_id: null },
	{ kind: 'email_domain', value: 'stadtwerke.example', source: 'learned', topic_id: null },
	{ kind: 'customer_number', value: '4711', source: 'rejected', topic_id: null }
] as const;

describe('identifiers', () => {
	it('offers the kinds as the API names them', () => {
		type Flag = 'contact' | 'person' | 'at_contact' | 'names_user';
		type Kinds = Record<string, Record<Flag, boolean>>;
		const kinds = (openapi as unknown as { 'x-identifier-kinds': Kinds })['x-identifier-kinds'];
		const having = (...flags: Flag[]) =>
			Object.keys(kinds)
				.filter((kind) => flags.every((flag) => kinds[kind][flag]))
				.sort();
		expect(identifierKinds().sort()).toEqual(having('at_contact'));
		expect(personKinds().sort()).toEqual(having('person'));
		expect(namingKinds().sort()).toEqual(having('at_contact', 'names_user'));
		expect(Object.keys(kinds).filter((kind) => !isKind(kind))).toEqual([]);
	});

	it('offers the kinds by their labels, those of a person alone in a group below for admins', () => {
		const labels = (options: { label: string }[]) => options.map((option) => option.label);
		const sorted = (list: string[]) => [...list].sort((a, b) => a.localeCompare(b));
		const shared = kindOptions(false);
		expect(shared.some((option) => personOnlyKinds().includes(option.value as never))).toBe(false);
		expect(labels(shared)).toEqual(sorted(labels(shared)));
		const all = kindOptions(true);
		const theirs = all.slice(shared.length);
		expect(all.slice(0, shared.length)).toEqual(shared);
		expect(theirs.map((option) => option.value).sort()).toEqual(personOnlyKinds().sort());
		expect(labels(theirs)).toEqual(sorted(labels(theirs)));
		expect(theirs.every((option) => option.group === m.identifier_kinds_of_person())).toBe(true);
	});

	it('keeps a kind a rule has, for a person who is no admin or a kind it does not know', () => {
		const [kind] = personOnlyKinds();
		expect(kindOptions(false, kind).map((option) => option.value)).toContain(kind);
		expect(kindOptions(false, 'gone_kind').map((option) => option.value)).toContain('gone_kind');
	});

	it('sends the entered and the rejected ones, not the learned ones', () => {
		const rows = rowsOf([...stored]);
		rows.push({ ...rows[0], key: 99, value: '  ' });
		expect(changesOf(rows)).toEqual({
			identifiers: [{ kind: 'iban', value: 'DE89370400440532013000' }],
			rejected_identifiers: [{ kind: 'customer_number', value: '4711' }]
		});
	});

	it('sends a user’s numbers with the topics their contacts enable, and the declined ones', () => {
		const rows = rowsOf([
			{ contact_id: 'c1', kind: 'personnel_number', value: ' 12345 ', topic_id: 'work' },
			{ contact_id: 'c2', kind: 'customer_number', value: 'K2002', topic_id: 'work' },
			{ contact_id: 'c2', kind: 'customer_number', value: 'K3003', source: 'rejected' },
			{ contact_id: 'c2', kind: 'customer_number', value: 'K4004', source: 'learned' },
			{ contact_id: '', kind: 'customer_number', value: 'K5005' }
		]);
		expect(numbersOf(rows, (contact) => (contact === 'c1' ? ['work'] : []))).toEqual({
			numbers: [
				{ contact_id: 'c1', kind: 'personnel_number', value: '12345', topic_id: 'work' },
				{ contact_id: 'c2', kind: 'customer_number', value: 'K2002' }
			],
			declined_numbers: [{ contact_id: 'c2', kind: 'customer_number', value: 'K3003' }]
		});
	});
});

describe('the label of a kind', () => {
	it('is the kind as written for one this UI does not know', () => {
		expect(kindLabel('vehicle_id')).toBe('vehicle_id');
		expect(kindLabel('valueOf')).toBe('valueOf');
		expect(kindLabel('iban')).toBe(m.identifier_kind_iban());
	});
});

describe('an identifier as it is printed', () => {
	it('groups an IBAN by four, however it is kept, and leaves the others', () => {
		expect(printed('iban', 'DE89370400440532013000')).toBe('DE89 3704 0044 0532 0130 00');
		expect(printed('iban', 'DE89 3704 0044 0532 0130 00')).toBe('DE89 3704 0044 0532 0130 00');
		expect(printed('customer_number', 'KD 4711')).toBe('KD 4711');
	});
});

describe('the user a number belongs to', () => {
	it('sends it with customer and personnel numbers only', () => {
		const rows = rowsOf([
			{
				kind: 'customer_number',
				value: 'K-4711',
				source: 'manual',
				topic_id: null,
				user_id: 'erika'
			},
			{ kind: 'iban', value: 'DE89370400440532013000', source: 'manual', topic_id: null }
		]);
		rows[1].user_id = 'erika';
		expect(changesOf(rows).identifiers).toEqual([
			{ kind: 'customer_number', value: 'K-4711', user_id: 'erika' },
			{ kind: 'iban', value: 'DE89370400440532013000' }
		]);
	});

	it('names every kind of a person', () => {
		expect(personKinds().map(kindLabel)).toEqual([
			m.identifier_kind_iban(),
			m.identifier_kind_tax_id(),
			m.identifier_kind_social_security_number(),
			m.identifier_kind_health_insurance_number(),
			m.identifier_kind_email_address(),
			m.identifier_kind_child_benefit_number()
		]);
	});
});

describe('the topic of an identifier', () => {
	it('is sent where the contact enables it, never with a rejected one', () => {
		const rows = rowsOf([
			{ kind: 'personnel_number', value: '4711', source: 'manual', topic_id: 'p1' },
			{ kind: 'customer_number', value: 'KV-1', source: 'manual', topic_id: 'p2' },
			{ kind: 'iban', value: 'DE89370400440532013000', source: 'rejected', topic_id: null }
		]);
		expect(changesOf(rows, ['p1'])).toEqual({
			identifiers: [
				{ kind: 'personnel_number', value: '4711', topic_id: 'p1' },
				{ kind: 'customer_number', value: 'KV-1' }
			],
			rejected_identifiers: [{ kind: 'iban', value: 'DE89370400440532013000' }]
		});
	});
});

describe('the identifier a change failed on', () => {
	const rows = rowsOf([
		{ kind: 'iban', value: 'DE89 3704 0044 0532 0130 00' },
		{ kind: 'customer_number', value: '4711' }
	]);
	const problem = (detail: string, reason?: Pick<ProblemParts, 'code' | 'params'>): ApiError =>
		refusal(409, { detail, ...reason });

	it('is the one its reason names, whatever the language of the text', () => {
		const taken = problem("'DE89370400440532013000' is already an identifier of the contact 'X'", {
			code: 'identifier_of_contact',
			params: { value: 'DE89370400440532013000', contact: 'X' }
		});
		expect(refusedRow(taken, rows)?.value).toBe('DE89 3704 0044 0532 0130 00');
		// Typed in small letters too.
		const [typed] = rowsOf([{ kind: 'iban', value: 'de89 3704 0044 0532 0130 00' }]);
		expect(refusedRow(taken, [typed])).toBe(typed);
	});

	it('is the one the text quotes for an error without a code', () => {
		expect(refusedRow(problem("'4711' is not allowed"), rows)?.value).toBe('4711');
		expect(refusedRow(problem('something else'), rows)).toBeUndefined();
		expect(refusedRow(new Error('x'), rows)).toBeUndefined();
	});
});
