import { afterEach, describe, expect, it } from 'vitest';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import { formatList, formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import {
	ACTION_LABELS,
	actionTemplate,
	CHANNEL_LABELS,
	dateBaseLabel,
	describeAction,
	describeCondition,
	describeDate,
	describeTriggers,
	fieldLabel,
	operatorLabel,
	partLabel,
	pathOperatorLabel,
	problemText,
	TRIGGER_LABELS
} from './describe.ts';
import {
	dateToApi,
	LIMITS,
	newAction,
	newCondition,
	newDate,
	SOURCE_PARTS,
	type ApiAction,
	type DateNode,
	type Problem
} from './model.ts';
import { fieldOf, lookupOf, userOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';

function textField(id: string, name: string, data_type: FieldDefinition['data_type']) {
	return fieldOf({ id, name, key: name.toLowerCase(), data_type });
}

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	spaces: [],
	fields: [
		textField('f1', 'Notiz', 'text'),
		textField('f2', 'Betrag', 'amount'),
		textField('f3', 'Menge', 'number'),
		textField('f4', 'Kündbar bis', 'date'),
		textField('f5', 'Laufzeit', 'period')
	]
});

describe('the template of an action', () => {
	it('is the title, the review reason and a text field value', () => {
		expect(actionTemplate({ type: 'set_title', template: '{{ contact }}' }, lookup)).toEqual({
			lead: `${m.rule_action_set_title()}: `,
			template: '{{ contact }}'
		});
		expect(actionTemplate({ type: 'force_review', reason: 'Prüfen' }, lookup)?.template).toBe(
			'Prüfen'
		);
		expect(
			actionTemplate({ type: 'set_field', field_id: 'f1', value: '{{ title }}' }, lookup)
		).toEqual({ lead: `${m.rule_action_set_field()}: Notiz = `, template: '{{ title }}' });
	});

	it('is absent from other actions and fixed values', () => {
		const amount = { amount: '1.00', currency: 'EUR' };
		expect(actionTemplate({ type: 'set_field', field_id: 'f2', value: amount }, lookup)).toBeNull();
		expect(actionTemplate({ type: 'add_tags', tag_ids: [] }, lookup)).toBeNull();
	});

	it('is the value of a field of any type given as a template', () => {
		const value = '{{ steps.erp.total }} EUR';
		expect(actionTemplate({ type: 'set_field', field_id: 'f2', value }, lookup)?.template).toBe(
			value
		);
	});
});

describe('a notification', () => {
	it('names whom it goes to and its title', () => {
		const editors: ApiAction = {
			type: 'notify',
			recipients: 'editors',
			user_ids: [],
			title: 'Frist',
			text: ''
		};
		expect(describeAction(editors, lookup)).toBe(
			`${m.rule_action_notify()} ${m.rule_notify_editors()}: ${m.rule_quoted({ text: 'Frist' })}`
		);
		const named: ApiAction = { ...editors, recipients: 'users', user_ids: ['u1', 'gone'] };
		const people = lookupOf({ ...lookup, users: [userOf({ id: 'u1', display_name: 'Erika' })] });
		expect(describeAction(named, people)).toBe(
			`${m.rule_action_notify()} ${formatList(['Erika', m.user_unknown()])}: ${m.rule_quoted({ text: 'Frist' })}`
		);
		expect(actionTemplate(named, people)).toEqual({
			lead: `${m.rule_action_notify()} ${formatList(['Erika', m.user_unknown()])}: `,
			template: 'Frist'
		});
	});
});

describe('a step that calls a webhook', () => {
	const hooks = lookupOf({ ...lookup, webhooks: [{ id: 'w1', name: 'ERP', owner_id: 'u1' }] });

	it.each([
		['w1', () => 'ERP'],
		['gone', m.rule_webhook_unknown]
	] as const)('names the webhook %s, one gone as such', (webhook_id, name) => {
		expect(describeAction({ type: 'send_webhook', webhook_id }, hooks)).toBe(
			`${m.rule_action_send_webhook()}: ${name()}`
		);
		const ask = newAction('ask_webhook', { webhook_id, name: 'bill' });
		expect(describeAction(ask, hooks)).toBe(
			`${m.rule_action_ask_webhook()}: ${name()} ${m.rule_ask_as({ name: 'bill' })}`
		);
	});
});

describe('a step that sets the resubmission', () => {
	it('says its day, and its note where it has one', () => {
		const day = { ...newDate(), base: 'field', fieldId: 'f4', direction: 'on' } as const;
		const said = (note: string) =>
			describeAction(newAction('set_resubmission', { date: dateToApi(day), note }), lookup);
		const label = m.rule_action_set_resubmission();
		const when = m.rule_date_on({ base: 'Kündbar bis' });
		expect(said('')).toBe(`${label}: ${when}`);
		expect(said('Kündigen')).toBe(`${label}: ${when}, ${m.rule_quoted({ text: 'Kündigen' })}`);
	});
});

describe('a fixed value of a field', () => {
	it('is written as its type shows it: a number in the format of the user', () => {
		expect(describeAction({ type: 'set_field', field_id: 'f3', value: '12345.5' }, lookup)).toBe(
			`${m.rule_action_set_field()}: Menge = ${formatNumber(12345.5)}`
		);
	});
});

describe('the words of a rule', () => {
	it('name every action, occasion and channel by its own text', () => {
		for (const [prefix, labels] of Object.entries({
			rule_action: ACTION_LABELS,
			rule_trigger: TRIGGER_LABELS,
			rule_channel: CHANNEL_LABELS
		})) {
			const texts = Object.keys(labels).map((key) => [
				key,
				m[`${prefix}_${key}` as keyof typeof m]
			]);
			expect(labels).toStrictEqual(Object.fromEntries(texts));
		}
	});

	it('name each part of a mail as the choice after "Mail" does', () => {
		for (const field of SOURCE_PARTS.mail)
			expect(fieldLabel(field), field).toBe(m.rule_field_of_mail({ field: partLabel(field) }));
	});

	it('tell more from less, and there from missing', () => {
		expect(operatorLabel('field', 'gt', 'number')).toBe(m.rule_op_number_gt());
		expect(operatorLabel('field', 'lt', 'number')).toBe(m.rule_op_number_lt());
		expect(operatorLabel('contact', 'present')).toBe(m.rule_op_present());
		expect(operatorLabel('contact', 'missing')).toBe(m.rule_op_missing());
	});
});

describe('operators in the words of a period', () => {
	it('starts after, ends before, overlaps', () => {
		expect(operatorLabel('field', 'gt', 'period')).toBe(m.rule_op_period_gt());
		expect(operatorLabel('field', 'lt', 'period')).toBe(m.rule_op_period_lt());
		expect(operatorLabel('field', 'overlaps', 'period')).toBe(m.rule_op_overlaps());
		expect(operatorLabel('field', 'gt', 'date')).toBe(m.rule_op_date_gt());
	});
});

describe('operators in the words of a relation', () => {
	it('refers to a document of a type, to any or to none', () => {
		expect(operatorLabel('relation', 'is')).toBe(m.rule_op_relation_is());
		expect(operatorLabel('relation', 'present')).toBe(m.rule_op_relation_present());
		expect(operatorLabel('relation', 'missing')).toBe(m.rule_op_relation_missing());
	});
});

describe('a condition on a fact', () => {
	it('names a kind this UI does not know as written', () => {
		const node = newCondition('fact');
		node.factKind = 'vehicle_id';
		expect(describeCondition(node, null)).toContain('vehicle_id');
	});
});

describe('conditions on the intake folder', () => {
	const folders = lookupOf({ ...lookup, folders: [{ id: 'i1', name: 'Scanner' }] });
	const condition = (
		field: 'folder' | 'folder_subfolder',
		op: 'is' | 'matches',
		value: string
	) => ({
		kind: 'condition' as const,
		key: 'c1',
		field,
		op,
		value,
		fieldId: null,
		caseSensitive: false,
		path: null,
		factKind: null,
		factRole: null
	});

	it('read as the folder by name and a part of it as "Ordner: …"', () => {
		expect(describeCondition(condition('folder', 'is', 'i1'), folders)).toBe(
			`${m.rule_field_folder()} ${m.rule_op_is()} Scanner`
		);
		expect(describeCondition(condition('folder_subfolder', 'matches', '**/post'), folders)).toBe(
			`${m.rule_field_of_folder({ field: m.folder_rule_field_subfolder() })} ` +
				`${m.rule_op_path_matches()} ${m.rule_quoted({ text: '**/post' })}`
		);
	});

	it('say "passt auf Muster" for a path, in a folder rule as well', () => {
		expect(operatorLabel('folder_filename', 'matches')).toBe(m.rule_op_path_matches());
		expect(pathOperatorLabel('matches')).toBe(m.rule_op_path_matches());
		expect(pathOperatorLabel('contains')).toBe(m.rule_op_contains());
		expect(operatorLabel('text', 'matches')).toBe(m.rule_op_matches());
	});
});

describe('conditions on what a mail was marked with', () => {
	it.each([
		['mail_flag', 'red', m.mail_flag_red()],
		['mail_importance', 'high', m.mail_importance_high()]
	] as const)('name the value of %s in words', (field, value, said) => {
		const condition = { ...newCondition(field), op: 'is' as const, value };
		expect(describeCondition(condition, lookup).endsWith(said)).toBe(true);
	});
});

describe('conditions on a text', () => {
	it('quote what is looked for, but for a keyword, which is one of the tags of a mail', () => {
		const said = (field: 'mail_subject' | 'mail_keyword', value: string) =>
			describeCondition({ ...newCondition(field), op: 'contains', value }, lookup);
		expect(said('mail_subject', 'Mahnung')).toBe(
			`${fieldLabel('mail_subject')} ${m.rule_op_contains()} ${m.rule_quoted({ text: 'Mahnung' })}`
		);
		expect(said('mail_keyword', 'Lekto')).toBe(
			`${fieldLabel('mail_keyword')} ${m.rule_op_tags_contains()} Lekto`
		);
	});

	it('say where a pattern heeds the case', () => {
		const pattern = { ...newCondition('text'), op: 'matches' as const, value: 'RE-1' };
		const text = `${m.rule_field_text()} ${m.rule_op_matches()} ${m.rule_quoted({ text: 'RE-1' })}`;
		expect(describeCondition(pattern, lookup)).toBe(text);
		expect(describeCondition({ ...pattern, caseSensitive: true }, lookup)).toBe(
			`${text} (${m.rule_case_sensitive()})`
		);
	});
});

describe('conditions on groups', () => {
	const groups = lookupOf({
		...lookup,
		tags: [
			{
				id: 'g1',
				name: 'Health insurer',
				path: ['Insurer', 'Health insurer'],
				parent_id: 'g0',
				scope: 'contact',
				assignment: 'manual',
				shown: false,
				created_at: '2026-10-16T12:00:00Z'
			}
		]
	});

	it('read as the group with its path, in the words of tags', () => {
		const condition = {
			kind: 'condition' as const,
			key: 'c1',
			field: 'contact_group' as const,
			op: 'contains' as const,
			value: 'g1',
			fieldId: null,
			caseSensitive: false,
			path: null,
			factKind: null,
			factRole: null
		};
		expect(describeCondition(condition, groups)).toBe(
			`${m.rule_field_contact_group()} ${m.rule_op_tags_contains()} Insurer › Health insurer`
		);
		expect(operatorLabel('document_type_group', 'in')).toBe(m.rule_op_tags_in());
	});
});

describe('the topic', () => {
	const topics = lookupOf({
		...lookup,
		tags: [
			{
				id: 't1',
				name: 'Health',
				path: ['Insurance', 'Health'],
				parent_id: 't0',
				scope: 'topic',
				assignment: 'auto',
				shown: true,
				created_at: '2026-10-17T12:00:00Z'
			}
		]
	});

	it('reads as one value with its path, in the words of a contact', () => {
		const condition = {
			kind: 'condition' as const,
			key: 'c1',
			field: 'topic' as const,
			op: 'is' as const,
			value: 't1',
			fieldId: null,
			caseSensitive: false,
			path: null,
			factKind: null,
			factRole: null
		};
		expect(describeCondition(condition, topics)).toBe(
			`${m.field_topic()} ${m.rule_op_is()} Insurance › Health`
		);
		expect(describeAction({ type: 'set_topic', topic_id: 't1' }, topics)).toBe(
			`${m.rule_action_set_topic()}: Insurance › Health`
		);
	});
});

describe('where a rule files', () => {
	afterEach(() => session.clear());

	const spaces = lookupOf({
		...lookup,
		spaces: [
			{ id: 's1', name: 'Haushalt', personal_of: null },
			{ id: 'p3', name: 'Personal', personal_of: 'u3' }
		],
		users: [
			{ id: 'u2', username: 'erika', personal_space_id: 'p2' },
			{ id: 'u3', username: 'jane', personal_space_id: 'p3' }
		]
	});

	it('names a known space, and the personal space of another user as a hand-over', () => {
		const label = m.rule_action_set_space();
		expect(describeAction({ type: 'set_space', space_id: 's1' }, spaces)).toBe(
			`${label}: Haushalt`
		);
		expect(describeAction({ type: 'set_space', space_id: 'p2' }, spaces)).toBe(
			`${label}: ${m.move_hand_over({ name: 'erika' })}`
		);
		// Also one the caller is a member of.
		expect(describeAction({ type: 'set_space', space_id: 'p3' }, spaces)).toBe(
			`${label}: ${m.move_hand_over({ name: 'jane' })}`
		);
		expect(describeAction({ type: 'set_space', space_id: 'gone' }, spaces)).toBe(
			`${label}: ${m.rule_unknown()}`
		);
	});

	it("names the caller's own personal space as theirs", () => {
		signIn('user', { id: 'u3', username: 'jane' });
		expect(describeAction({ type: 'set_space', space_id: 'p3' }, spaces)).toBe(
			`${m.rule_action_set_space()}: ${m.space_personal()}`
		);
	});
});

describe('the trigger date in words', () => {
	const date = (changes: Partial<DateNode>): DateNode => ({ ...newDate(), ...changes });

	it('names the base, the shift and the end', () => {
		const due = { base: 'field', fieldId: 'f4' } as const;
		const days = m.rule_date_days({ count: formatNumber(14) });
		expect(describeDate(date(due), lookup)).toBe(
			m.rule_date_before({ shift: days, base: 'Kündbar bis' })
		);
		const month = m.rule_date_months_one({ count: formatNumber(1) });
		expect(
			describeDate(date({ ...due, direction: 'after', count: 1, unit: 'months' }), lookup)
		).toBe(m.rule_date_after({ shift: month, base: 'Kündbar bis' }));
		const term = { base: 'field', fieldId: 'f5', bound: 'end' } as const;
		expect(describeDate(date({ ...term, direction: 'on', endOf: 'year' }), lookup)).toBe(
			m.rule_date_at_end_year({
				when: m.rule_date_on({ base: m.rule_date_base_end({ field: 'Laufzeit' }) })
			})
		);
		expect(describeDate(date({ base: 'field', fieldId: 'gone', direction: 'on' }), lookup)).toBe(
			m.rule_date_on({ base: m.rule_unknown() })
		);
	});

	it('stands for the trigger among the others', () => {
		const on = date({ base: 'added', direction: 'on' });
		expect(describeTriggers(['ingest', 'date'], on, lookup)).toBe(
			`${m.rule_trigger_ingest()} · ${m.rule_date_on({ base: m.rule_date_base_added() })}`
		);
		expect(describeTriggers(['date'], null, lookup)).toBe(m.rule_trigger_date());
	});
});

describe('what is wrong with a part of a rule', () => {
	it.each(['number', 'amount', 'period', 'date', 'field', 'operator', 'value', 'choose'] as const)(
		'names a wrong %s by its own words',
		(code) => {
			expect(problemText({ code })).toBe(m[`rule_error_${code}`]());
		}
	);

	it.each<[Problem, string]>([
		[{ code: 'pattern' }, m.rule_error_pattern({ max: formatNumber(LIMITS.stars) })],
		[{ code: 'shift', params: { max: 3650 } }, m.rule_error_shift({ max: formatNumber(3650) })]
	])('names the limit: %o', (problem, text) => {
		expect(problemText(problem)).toBe(text);
	});
});

describe('what a date counts from and is compared with', () => {
	it.each([
		['resubmission', m.rule_date_base_resubmission, m.rule_field_resubmission],
		['retention', m.rule_date_base_retention, m.rule_field_retention]
	] as const)(
		'names the %s by its own words, its operators those of a day',
		(field, base, words) => {
			expect(dateBaseLabel({ base: field, fieldId: null, bound: null }, null)).toBe(base());
			expect(fieldLabel(field)).toBe(words());
			expect(operatorLabel(field, 'lt')).toBe(operatorLabel('field', 'lt', 'date'));
			expect(operatorLabel(field, 'lt')).not.toBe(operatorLabel('field', 'lt'));
		}
	);
});

describe('a condition on what is chosen by name', () => {
	const named = lookupOf({
		...lookup,
		mailboxes: [{ id: 'm1', name: 'Büro', keywords: [] }],
		documentTypes: [{ id: 'dt1', name: 'Rechnung' }]
	});

	it.each([
		['mail_mailbox', 'm1', 'Büro'],
		['relation', 'dt1', 'Rechnung']
	] as const)('names the %s', (field, id, name) => {
		const node = { ...newCondition(field), op: 'is' as const, value: id };
		expect(describeCondition(node, named).endsWith(name)).toBe(true);
	});
});
