// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { ApiError } from '#lib/api/problem.ts';
import { problemOf, type ProblemParts } from '#lib/testing/api.ts';
import type { ReasonCode } from '#lib/reasons.ts';
import { keyAt, saveErrors } from './errors.ts';
import {
	FIELD_TYPE_OPERATORS,
	CONDITION_FIELD_OPERATORS,
	LIMITS,
	asFixed,
	asTemplate,
	isTemplated,
	canAddGroup,
	changeField,
	changeConditionField,
	changeOperator,
	conditionsDropped,
	conditionsOf,
	fromApi,
	move,
	newAction,
	newCondition,
	newGroup,
	newDate,
	newModel,
	referencedIds,
	toApi,
	validate,
	type ApiCondition,
	type ApiDefinition,
	type ApiGroup,
	type FieldInfo,
	type ConditionNode,
	type GroupNode,
	type RuleModel
} from './model.ts';
import cases from './check-cases.json';

/** A refused save as the API sends it: the English `detail`, a reason where the core gives one. */
const failed = (status: number, detail: string, parts: ProblemParts = {}) =>
	new ApiError(status, problemOf(status, { detail, ...parts }), null);

const ID = (n: number) => `01999d5e-${String(n).padStart(4, '0')}-7c1e-b6a3-2f4d5e6f7a8b`;

const FIELDS: FieldInfo[] = [
	{ id: ID(101), data_type: 'text', choices: [] },
	{ id: ID(102), data_type: 'link', choices: [] },
	{ id: ID(103), data_type: 'number', choices: [] },
	{ id: ID(104), data_type: 'amount', choices: [] },
	{ id: ID(105), data_type: 'date', choices: [] },
	{ id: ID(106), data_type: 'boolean', choices: [] },
	{ id: ID(107), data_type: 'choice', choices: ['monthly', 'yearly'] },
	{ id: ID(108), data_type: 'period', choices: [] }
];

/** A condition as the API answers with it. */
function cond(
	field: ApiCondition['field'],
	op: ApiCondition['op'],
	value: ApiCondition['value'] = null,
	extra: Partial<ApiCondition> = {}
): ApiCondition {
	return { field, op, value, field_id: null, case_sensitive: false, ...extra };
}

const fieldCondition = (n: number, op: ApiCondition['op'], value: ApiCondition['value'] = null) =>
	cond('field', op, value, { field_id: ID(n) });

const EVERY_CONDITION: ApiCondition[] = [
	cond('contact', 'is', ID(1)),
	cond('contact', 'in', [ID(2), ID(1)]),
	cond('contact', 'present'),
	cond('document_type', 'missing'),
	cond('document_type', 'in', [ID(3)]),
	cond('relation', 'in', [ID(3)]),
	cond('relation', 'present'),
	cond('tags', 'contains', ID(4)),
	cond('tags', 'in', [ID(5), ID(4)]),
	cond('tags', 'present'),
	cond('tags', 'missing'),
	cond('channel', 'is', 'web'),
	cond('channel', 'in', ['api', 'migration']),
	cond('text', 'contains', ' Rechnung '),
	cond('text', 'matches', 'Rechnung\\s+Nr', { case_sensitive: true }),
	cond('document_date', 'is', '2026-01-31'),
	cond('document_date', 'gt', '2025-12-31'),
	cond('document_date', 'lt', '2027-01-01'),
	cond('document_date', 'present'),
	fieldCondition(101, 'is', 'Muster AG'),
	fieldCondition(101, 'in', ['Muster AG', 'Muster KG']),
	fieldCondition(101, 'contains', 'muster'),
	fieldCondition(101, 'matches', '^A'),
	fieldCondition(102, 'is', 'https://example.org'),
	fieldCondition(103, 'gt', '12.5'),
	fieldCondition(103, 'is', '3'),
	fieldCondition(104, 'lt', { amount: '100', currency: 'EUR' }),
	fieldCondition(105, 'gt', '2026-01-01'),
	fieldCondition(106, 'is', true),
	fieldCondition(106, 'is', false),
	fieldCondition(106, 'missing'),
	fieldCondition(107, 'is', 'monthly'),
	fieldCondition(107, 'in', ['monthly', 'yearly'])
];

const EVERY_ACTION: ApiDefinition['actions'] = [
	{ type: 'set_space', space_id: ID(10) },
	{ type: 'set_contact', contact_id: ID(1) },
	{ type: 'set_document_type', document_type_id: ID(3) },
	{
		type: 'set_title',
		template: "{{ contact }} {{ document_type }} {{ document_date | date: '%Y' }} {{ filename }}"
	},
	{ type: 'add_tags', tag_ids: [ID(4), ID(5)] },
	{ type: 'remove_tags', tag_ids: [ID(6)] },
	{ type: 'set_field', field_id: ID(104), value: { amount: '12.50', currency: 'EUR' } },
	{ type: 'set_field', field_id: ID(106), value: false },
	{ type: 'force_review', reason: 'check the contract term' },
	{ type: 'notify', recipients: 'users', user_ids: [ID(20), ID(21)], title: 'Term', text: 'Soon' }
];

function definition(conditions: ApiGroup, actions = EVERY_ACTION): ApiDefinition {
	return {
		name: 'Everything',
		priority: 250,
		triggers: ['change', 'ingest'],
		date: null,
		conditions,
		actions
	};
}

/** Groups `depth` deep, the innermost holding `items`. */
function nested(depth: number, items: ApiCondition[]): ApiGroup {
	let group: ApiGroup = { any: items, not: true };
	for (let level = 1; level < depth; level++) {
		group =
			level % 2
				? { all: [cond('text', 'contains', `x${level}`), group], not: false }
				: { any: [group], not: level === 2 };
	}
	return group;
}

describe('the rule model', () => {
	it('gives every condition and action back unchanged', () => {
		const api = definition({ all: EVERY_CONDITION, not: false });
		expect(toApi(fromApi(api))).toEqual(api);
	});

	it('gives a notification to the editors back unchanged', () => {
		const api = definition({ all: [], not: false }, [
			{ type: 'notify', recipients: 'editors', user_ids: [], title: 'Term', text: '' }
		]);
		expect(toApi(fromApi(api))).toEqual(api);
	});

	it('keeps the persons of a notification while the editors are chosen, and sends none then', () => {
		const model = fromApi(
			definition({ all: [], not: false }, [
				{ type: 'notify', recipients: 'users', user_ids: [ID(20)], title: 'Term', text: '' }
			])
		);
		const action = model.actions[0];
		if (action.type !== 'notify') throw new Error('a notification');
		action.recipients = 'editors';
		expect(validate(model, FIELDS)[action.key]).toBeUndefined();
		expect(toApi(model).actions[0]).toEqual({
			type: 'notify',
			recipients: 'editors',
			user_ids: [],
			title: 'Term',
			text: ''
		});
		action.recipients = 'users';
		expect(toApi(model).actions[0]).toMatchObject({ recipients: 'users', user_ids: [ID(20)] });
	});

	it('does not count the persons of a notification while the editors are chosen', () => {
		const model = fromApi(
			definition({ all: [], not: false }, [
				{
					type: 'notify',
					recipients: 'users',
					user_ids: Array.from({ length: 25 }, (_, i) => ID(i + 1)),
					title: 'Term',
					text: ''
				}
			])
		);
		const action = model.actions[0];
		if (action.type !== 'notify') throw new Error('a notification');
		expect(validate(model, FIELDS)[action.key]).toBeDefined();
		action.recipients = 'editors';
		expect(validate(model, FIELDS)[action.key]).toBeUndefined();
	});

	it('keeps repeated values of a list', () => {
		const api = definition({
			all: [cond('channel', 'in', ['web', 'web']), cond('tags', 'in', [ID(4), ID(4)])],
			not: false
		});
		expect(toApi(fromApi(api))).toEqual(api);
	});

	it('keeps nesting, negation and limits unchanged', () => {
		const deep = definition(nested(LIMITS.depth, [cond('channel', 'is', 'api')]));
		expect(toApi(fromApi(deep))).toEqual(deep);
		const many = definition({
			any: Array.from({ length: LIMITS.conditions }, (_, n) => cond('text', 'contains', `t${n}`)),
			not: false
		});
		const model = fromApi(many);
		expect(conditionsOf(model.conditions)).toHaveLength(LIMITS.conditions);
		expect(toApi(model)).toEqual(many);
		expect(validate(model, FIELDS)).toEqual({});
	});

	it('round-trips references to deleted things as they are', () => {
		const api = definition({ all: [cond('contact', 'is', ID(999))], not: false }, [
			{ type: 'add_tags', tag_ids: [ID(998)] }
		]);
		expect(toApi(fromApi(api))).toEqual(api);
	});

	it('sorts triggers and tags as the API does, and drops the keys', () => {
		const model = newModel();
		model.name = 'Tax';
		model.triggers = ['ingest', 'change'];
		model.actions.push({ ...newAction('add_tags'), tag_ids: [ID(5), ID(4)] } as never);
		const out = toApi(model);
		expect(out.triggers).toEqual(['change', 'ingest']);
		expect(out.actions).toEqual([{ type: 'add_tags', tag_ids: [ID(4), ID(5)] }]);
	});

	it('offers the comparisons of each field in this order, the first as its default', () => {
		// Which comparisons, the core's: backend/tests/unit/test_rule_operators_web.py.
		expect(CONDITION_FIELD_OPERATORS).toEqual({
			contact: ['is', 'in', 'present', 'missing'],
			contact_group: ['contains', 'in', 'present', 'missing'],
			document_type: ['is', 'in', 'present', 'missing'],
			document_type_group: ['contains', 'in', 'present', 'missing'],
			topic: ['is', 'in', 'present', 'missing'],
			tags: ['contains', 'in', 'present', 'missing'],
			channel: ['is', 'in'],
			text: ['contains', 'matches'],
			document_date: ['is', 'gt', 'lt', 'present', 'missing'],
			resubmission: ['is', 'gt', 'lt', 'present', 'missing'],
			retention: ['is', 'gt', 'lt', 'present', 'missing'],
			hidden: ['is'],
			step: ['is', 'in', 'contains', 'gt', 'lt', 'present', 'missing'],
			fact: ['present', 'missing', 'is', 'in', 'matches'],
			relation: ['present', 'missing', 'is', 'in'],
			mail_mailbox: ['is', 'in', 'present', 'missing'],
			mail_sender: ['ends_with', 'contains', 'is', 'starts_with'],
			mail_recipient: ['ends_with', 'contains', 'is', 'starts_with'],
			mail_to: ['ends_with', 'contains', 'is', 'starts_with'],
			mail_cc: ['ends_with', 'contains', 'is', 'starts_with'],
			mail_subject: ['ends_with', 'contains', 'is', 'starts_with'],
			mail_importance: ['is'],
			mail_keyword: ['contains', 'present', 'missing'],
			mail_flag: ['present', 'missing', 'is'],
			folder: ['is', 'in', 'present', 'missing'],
			folder_subfolder: ['matches', 'contains', 'is', 'starts_with', 'ends_with'],
			folder_filename: ['contains', 'is', 'starts_with', 'ends_with', 'matches']
		});
		expect(FIELD_TYPE_OPERATORS.boolean).toEqual(['is', 'present', 'missing']);
		expect(FIELD_TYPE_OPERATORS.choice).toEqual(['is', 'in', 'present', 'missing']);
		expect(FIELD_TYPE_OPERATORS.amount).toEqual(['is', 'gt', 'lt', 'present', 'missing']);
		expect(FIELD_TYPE_OPERATORS.link).toEqual(FIELD_TYPE_OPERATORS.text);
		expect(FIELD_TYPE_OPERATORS.period).toEqual([
			'is',
			'overlaps',
			'gt',
			'lt',
			'present',
			'missing'
		]);
	});
});

describe('a condition on facts', () => {
	it('goes to the API with its kind and comes back', () => {
		const model = newModel();
		const condition = model.conditions.items[0] as ConditionNode;
		changeConditionField(condition, 'fact', []);
		expect([condition.factKind, condition.op]).toEqual(['invoice_number', 'present']);
		condition.factKind = 'file_reference';
		const api = toApi(model);
		expect(api.conditions).toMatchObject({
			all: [{ field: 'fact', op: 'present', fact_kind: 'file_reference' }]
		});
		const again = fromApi(api).conditions.items[0] as ConditionNode;
		expect(again.factKind).toBe('file_reference');
	});
});

describe('editing conditions', () => {
	it('resets operator and value for another field or field', () => {
		const condition = newCondition('contact');
		condition.value = ID(1);
		changeConditionField(condition, 'text', FIELDS);
		expect([condition.op, condition.value]).toEqual(['contains', '']);
		changeConditionField(condition, 'field', FIELDS);
		changeField(condition, ID(106), FIELDS);
		expect([condition.op, condition.value]).toEqual(['is', true]);
		changeField(condition, ID(104), FIELDS);
		expect(condition.value).toEqual({ amount: '', currency: 'EUR' });
		// A period compares with a period, or with a date for starts after and ends before.
		changeField(condition, ID(108), FIELDS);
		expect([condition.op, condition.value]).toEqual(['is', { start: '', end: '' }]);
		changeOperator(condition, 'gt', FIELDS);
		expect(condition.value).toBe('');
	});

	it('keeps a value between one and a list', () => {
		const condition: ConditionNode = { ...newCondition('contact'), value: ID(1) };
		changeOperator(condition, 'in', FIELDS);
		expect(condition.value).toEqual([ID(1)]);
		changeOperator(condition, 'is', FIELDS);
		expect(condition.value).toBe(ID(1));
		changeOperator(condition, 'present', FIELDS);
		expect(condition.value).toBeNull();
		const text: ConditionNode = { ...newCondition('text'), value: 'x', caseSensitive: true };
		changeOperator(text, 'matches', FIELDS);
		changeOperator(text, 'contains', FIELDS);
		expect([text.value, text.caseSensitive]).toEqual(['x', false]);
	});

	it('moves items and stops groups at the depth limit', () => {
		const items = [1, 2, 3];
		move(items, 0, -1);
		move(items, 2, 1);
		move(items, 1, 1);
		expect(items).toEqual([1, 3, 2]);
		const model = fromApi(definition(nested(LIMITS.depth, [cond('channel', 'is', 'api')])));
		let innermost: GroupNode = model.conditions;
		while (innermost.items.some((item) => item.kind === 'group')) {
			innermost = innermost.items.find((item) => item.kind === 'group') as GroupNode;
		}
		expect(canAddGroup(model, innermost)).toBe(false);
		expect(canAddGroup(model, model.conditions)).toBe(true);
	});
});

describe('checking a rule', () => {
	function problems(model: RuleModel) {
		return Object.fromEntries(
			Object.entries(validate(model, FIELDS)).map(([key, problem]) => [key, problem.code])
		);
	}

	it('names every missing part by its key', () => {
		const model = newModel();
		model.priority = 1001;
		model.triggers = [];
		const empty = newGroup('any');
		model.conditions.items.push(empty);
		const condition = model.conditions.items[0] as ConditionNode;
		expect(problems(model)).toEqual({
			name: 'name',
			priority: 'priority',
			triggers: 'triggers',
			[condition.key]: 'choose',
			[empty.key]: 'group_empty',
			actions: 'actions_none'
		});
	});

	it('checks values by field and field type', () => {
		const model = newModel();
		model.name = 'x';
		model.actions = [{ ...newAction('force_review'), reason: 'why' } as never];
		const cases: [Partial<ConditionNode>, string | undefined][] = [
			[{ field: 'text', op: 'contains', value: '  ' }, 'value'],
			[{ field: 'text', op: 'matches', value: 'x'.repeat(201) }, 'text_long'],
			[{ field: 'document_date', op: 'gt', value: '31.12.2026' }, 'date'],
			[{ field: 'channel', op: 'in', value: [] }, 'list'],
			[{ field: 'field', op: 'is', value: 'x', fieldId: null }, 'field'],
			[{ field: 'field', op: 'gt', value: 'seven', fieldId: ID(103) }, 'number'],
			[
				{
					field: 'field',
					op: 'is',
					value: { amount: '1', currency: 'eur' },
					fieldId: ID(104)
				},
				'amount'
			],
			[{ field: 'field', op: 'contains', value: 'x', fieldId: ID(103) }, 'operator'],
			[{ field: 'field', op: 'in', value: ['monthly'], fieldId: ID(107) }, undefined],
			[{ field: 'field', op: 'missing', value: null, fieldId: ID(999) }, undefined],
			// Long text values are fine (other spellings of a number or a day: `check-cases.json`).
			[{ field: 'field', op: 'is', value: 'x'.repeat(600), fieldId: ID(101) }, undefined],
			[
				{
					field: 'field',
					op: 'overlaps',
					value: { start: '2026-09-30', end: '2026-09-01' },
					fieldId: ID(108)
				},
				'period'
			],
			[
				{
					field: 'field',
					op: 'is',
					value: { start: '2026-09-01', end: '2026-09-30' },
					fieldId: ID(108)
				},
				undefined
			],
			[{ field: 'field', op: 'gt', value: { start: '', end: '' }, fieldId: ID(108) }, 'date'],
			[{ field: 'field', op: 'lt', value: '2026-10-01', fieldId: ID(108) }, undefined],
			// A path's pattern is as long as a text, no regular expression (its form:
			// `check-cases.json`).
			[{ field: 'folder_filename', op: 'matches', value: 'x'.repeat(300) }, undefined],
			[{ field: 'folder_filename', op: 'ends_with', value: '' }, 'value'],
			[{ field: 'folder', op: 'is', value: '' }, 'choose']
		];
		for (const [change, code] of cases) {
			const condition = { ...newCondition(), ...change } as ConditionNode;
			model.conditions.items = [condition];
			expect(problems(model)[condition.key], JSON.stringify(change)).toBe(code);
		}
	});

	// The cases the core is checked with too (`backend/tests/unit/test_rule_checks_web.py`).
	it.each([
		...cases.path_patterns.map(
			(each) => [{ field: 'folder_subfolder', op: 'matches' }, each, 'pattern'] as const
		),
		...cases.numbers.map(
			(each) => [{ field: 'field', op: 'gt', fieldId: ID(103) }, each, 'number'] as const
		),
		...cases.dates.map((each) => [{ field: 'document_date', op: 'gt' }, each, 'date'] as const)
	])('takes of %o the value %o as the core does', (change, { value, accepted }, code) => {
		const model = newModel();
		const condition = { ...newCondition(), ...change, value } as ConditionNode;
		model.conditions.items = [condition];
		const found = problems(model)[condition.key];
		// An empty value is missing, not misspelled.
		expect(found).toBe(accepted ? undefined : value.trim() === '' ? 'value' : code);
	});

	it('checks actions and fields set twice; a global rule may do everything', () => {
		const model = newModel();
		model.name = 'x';
		model.conditions.items = [{ ...newCondition('channel'), value: 'web' }];
		const space = {
			...newAction('set_space'),
			space_id: ID(10)
		} as never as RuleModel['actions'][number];
		const title = {
			...newAction('set_title'),
			template: ''
		} as never as RuleModel['actions'][number];
		const first = {
			...newAction('set_contact'),
			contact_id: ID(1)
		} as never as RuleModel['actions'][number];
		const second = {
			...newAction('set_contact'),
			contact_id: ID(2)
		} as never as RuleModel['actions'][number];
		const tags = newAction('add_tags');
		model.actions = [space, title, first, second, tags];
		expect(problems(model)).toEqual({
			[title.key]: 'value',
			[second.key]: 'twice',
			[tags.key]: 'list'
		});
	});

	it('checks a field value as a template or as a fixed value', () => {
		const model = newModel();
		model.name = 'x';
		model.conditions.items = [{ ...newCondition('channel'), value: 'web' }];
		const cases: [string, unknown, boolean | undefined, string | undefined][] = [
			// A fixed value by its type; text another type cannot hold as JSON is a template.
			[ID(104), { amount: '1', currency: 'eur' }, undefined, 'amount'],
			[ID(104), '{{ steps.erp.total }} EUR', undefined, undefined],
			[ID(104), '  ', undefined, 'value'],
			[ID(103), '12,50', undefined, undefined],
			[ID(103), '12,50', false, 'number'],
			[ID(105), '15.03.2026', undefined, undefined],
			[ID(105), '15.03.2026', false, 'date'],
			[ID(107), '{{ steps.erp.state }}', undefined, undefined],
			[ID(107), 'x'.repeat(501), true, 'text_long'],
			[ID(106), 'ja', true, undefined]
		];
		for (const [field_id, value, templated, code] of cases) {
			const action = {
				...newAction('set_field'),
				field_id,
				value,
				...(templated === undefined ? {} : { templated })
			} as never as RuleModel['actions'][number];
			model.actions = [action];
			expect(problems(model)[action.key], JSON.stringify([field_id, value])).toBe(code);
		}
	});

	it('takes a topic like a contact: one value', () => {
		const model = newModel();
		model.name = 'x';
		model.conditions.items = [{ ...newCondition('topic'), value: ID(5) }];
		expect(model.conditions.items[0]).toMatchObject({ op: 'is' });
		const topic = newAction('set_topic');
		model.actions = [topic];
		expect(problems(model)).toEqual({ [topic.key]: 'choose' });
		expect(referencedIds({ ...topic, topic_id: ID(6) } as never)).toEqual([ID(6)]);
		expect(referencedIds(model.conditions.items[0] as never)).toEqual([ID(5)]);
	});
});

describe('errors of saving', () => {
	const model = fromApi(
		definition(
			{
				all: [
					cond('contact', 'is', ID(1)),
					{ any: [cond('tags', 'in', [ID(4)]), fieldCondition(103, 'gt', '1')], not: false }
				],
				not: false
			},
			[
				{ type: 'add_tags', tag_ids: [ID(4)] },
				{ type: 'set_space', space_id: ID(10) }
			]
		)
	);
	const group = model.conditions.items[1] as GroupNode;

	it('finds the block of a place', () => {
		expect(keyAt('conditions.all[1].any[1]', model)).toBe(group.items[1].key);
		expect(
			keyAt(
				'conditions.AllGroup[ConditionSchema].all.1.AnyGroup[ConditionSchema].any.0.ConditionSchema.value',
				model
			)
		).toBe(group.items[0].key);
		expect(keyAt('conditions', model)).toBe(model.conditions.key);
		expect(keyAt('actions[1]', model)).toBe(model.actions[1].key);
		expect(keyAt('actions.0.add_tags.tag_ids', model)).toBe(model.actions[0].key);
		expect(keyAt('conditions.all[7]', model)).toBeNull();
		expect(keyAt('name', model)).toBe('name');
	});

	it('keeps only the kinds of the blocks from request validation', () => {
		const detail = [
			'conditions.AllGroup[ConditionSchema].all.1.ConditionSchema.field: Field required',
			'conditions.AllGroup[ConditionSchema].all.1.AllGroup[ConditionSchema].all: Field required',
			"conditions.AllGroup[ConditionSchema].all.1.AnyGroup[ConditionSchema].any.0.ConditionSchema.op: Input should be 'is'",
			'conditions.AllGroup[ConditionSchema].all.1.AnyGroup[ConditionSchema].any.0.AllGroup[ConditionSchema].all: Field required',
			'conditions.AnyGroup[ConditionSchema].any: Field required'
		].join('; ');
		expect(saveErrors(failed(422, detail), model)).toEqual({
			byKey: { [group.items[0].key]: "Input should be 'is'" },
			general: null
		});
		// A message with "; " in it stays whole.
		const unknown = failed(422, 'actions[0]: unknown value x; templates know contact; and more');
		expect(saveErrors(unknown, model).byKey).toEqual({
			[model.actions[0].key]: 'unknown value x; templates know contact; and more'
		});
	});

	it('puts the errors of the trigger date at it', () => {
		const dated = newModel();
		dated.triggers = ['date'];
		dated.date = { ...newDate(), base: 'field', fieldId: ID(105) };
		const wrong = failed(422, "date: field 'Notiz' (text) holds no date");
		expect(saveErrors(wrong, dated)).toEqual({
			byKey: { date: "field 'Notiz' (text) holds no date" },
			general: null,
			dateFault: 'field'
		});
		const gone = failed(404, `field ${ID(105)} not found`, {
			code: 'not_found',
			params: { kind: 'field', id: ID(105) }
		});
		expect(saveErrors(gone, dated).byKey).toEqual({ date: m.rule_error_missing() });
		expect(saveErrors(gone, dated).dateFault).toBe('field');
	});

	it('says whether the error of the trigger date is about the shift or the date chosen', () => {
		const dated = newModel();
		dated.triggers = ['date'];
		dated.date = { ...newDate(), base: 'field', fieldId: ID(105) };
		const fault = (detail: string) => saveErrors(failed(422, detail), dated).dateFault;
		expect(fault('date.shift.count: Input should be less than or equal to 100000')).toBe('shift');
		expect(fault('date.shift: Field required')).toBe('shift');
		expect(fault('date.field_id: Field required')).toBe('field');
		expect(fault('date: base field needs a field')).toBe('field');
		// The first error at the date is the one shown.
		expect(fault('date.field_id: Field required; date.shift.count: Input should be valid')).toBe(
			'field'
		);
		expect(fault('name: too long; date.shift.count: Input should be valid')).toBe('shift');
		// A place the reason names.
		const placed = failed(422, 'unknown value x', {
			code: 'template_unknown_value',
			params: { at: 'date.shift.count' }
		});
		expect(saveErrors(placed, dated).dateFault).toBe('shift');
		// Nothing at the date: nothing to say.
		expect(saveErrors(failed(422, 'name: too long'), dated).dateFault).toBeUndefined();
	});

	it('puts messages next to their block', () => {
		const invalid = failed(422, "conditions.all[1].any[1]: operator 'contains' does not apply");
		expect(saveErrors(invalid, model)).toEqual({
			byKey: { [group.items[1].key]: "operator 'contains' does not apply" },
			general: null
		});
		const missing = failed(404, `tag ${ID(4)} not found`, {
			code: 'not_found',
			params: { kind: 'tag', id: ID(4) }
		});
		expect(saveErrors(missing, model).byKey).toEqual({
			[group.items[0].key]: m.rule_error_missing(),
			[model.actions[0].key]: m.rule_error_missing()
		});
		const forbidden = failed(403, "no write access to space 'Office'", {
			code: 'no_write_access_to_space',
			params: { space: 'Office' },
			space_id: ID(8)
		});
		expect(saveErrors(forbidden, model).byKey).toEqual({
			[model.actions[1].key]:
				`${m.error_forbidden()} ${m.reason_no_write_access_to_space({ space: 'Office' })}`
		});
		const elsewhere = failed(403, 'only admins change global rules', {
			code: 'admins_only',
			params: { action: 'change_global_rules' }
		});
		expect(saveErrors(elsewhere, model)).toEqual({
			byKey: {},
			general: `${m.error_forbidden()} ${m.reason_admins_only({ action: m.action_change_global_rules() })}`
		});
		const typed = fromApi(
			definition({ all: [cond('channel', 'is', 'web')], not: false }, [
				{ type: 'set_document_type', document_type_id: ID(9) }
			])
		);
		const type = failed(404, `document type ${ID(9)} not found`, {
			code: 'not_found',
			params: { kind: 'document type', id: ID(9) }
		});
		expect(Object.keys(saveErrors(type, typed).byKey)).toEqual([typed.actions[0].key]);
		const notified = fromApi(
			definition({ all: [cond('channel', 'is', 'web')], not: false }, [
				{ type: 'notify', recipients: 'users', user_ids: [ID(20)], title: 'T', text: '' }
			])
		);
		const person = failed(404, `user ${ID(20)} not found`, {
			code: 'not_found',
			params: { kind: 'user', id: ID(20) }
		});
		expect(saveErrors(person, notified).byKey).toEqual({
			[notified.actions[0].key]: m.rule_error_missing()
		});
		const other = failed(409, 'changed meanwhile');
		expect(saveErrors(other, model)).toEqual({ byKey: {}, general: 'changed meanwhile' });
	});

	it('says a person refused is deactivated where the master data know them so, else gone', () => {
		const notified = fromApi(
			definition({ all: [cond('channel', 'is', 'web')], not: false }, [
				{ type: 'notify', recipients: 'users', user_ids: [ID(20)], title: 'T', text: '' }
			])
		);
		const key = notified.actions[0].key;
		const person = failed(404, `user ${ID(20)} not found`, {
			code: 'not_found',
			params: { kind: 'user', id: ID(20) }
		});
		const user = (changes: Record<string, unknown>) =>
			({ id: ID(20), username: 'bob', ...changes }) as never;
		const known = (users: never[], spaces: never[] = []) =>
			saveErrors(person, notified, { users, spaces }).byKey;
		expect(known([user({ active: false })])).toEqual({ [key]: m.rule_error_deactivated() });
		// Deleted: gone, however the account stands.
		expect(known([user({ active: false, deleted_at: '2026-12-01T00:00:00Z' })])).toEqual({
			[key]: m.rule_error_missing()
		});
		expect(known([user({ active: true })])).toEqual({ [key]: m.rule_error_missing() });
		expect(known([])).toEqual({ [key]: m.rule_error_missing() });
		// A member of a space the users do not list.
		const space = { members: [{ user_id: ID(20), active: false }] } as never;
		expect(known([], [space])).toEqual({ [key]: m.rule_error_deactivated() });
		// Only a user is told so, whatever else shares the id.
		const tag = failed(404, `tag ${ID(20)} not found`, {
			code: 'not_found',
			params: { kind: 'tag', id: ID(20) }
		});
		expect(
			saveErrors(tag, notified, { users: [user({ active: false })], spaces: [] }).byKey
		).toEqual({ [key]: m.rule_error_missing() });
	});

	it("says an invalid pattern in the user's language, at the conditions that hold it", () => {
		// The API names no place, but its reason with a code.
		const refused = (code: ReasonCode, params: Record<string, unknown>, detail: string) =>
			failed(422, detail, { code, params });
		const patterned = fromApi(
			definition(
				{
					all: [
						cond('text', 'matches', '(a'),
						cond('text', 'contains', '(a'),
						{ any: [cond('text', 'matches', '(a'), cond('text', 'matches', 'b+')], not: false }
					],
					not: false
				},
				[]
			)
		);
		const inner = patterned.conditions.items[2] as GroupNode;
		const invalid = refused(
			'pattern_invalid',
			{ pattern: '(a', detail: 'missing ) at position 2' },
			"invalid pattern '(a': missing ) at position 2"
		);
		const message = m.reason_pattern_invalid({ pattern: '(a', detail: 'missing ) at position 2' });
		expect(saveErrors(invalid, patterned)).toEqual({
			byKey: { [patterned.conditions.items[0].key]: message, [inner.items[0].key]: message },
			general: null
		});
		// A pattern no condition holds (changed meanwhile), and any other reason without a
		// place: said in general, in the user's language all the same.
		expect(saveErrors(invalid, model)).toEqual({ byKey: {}, general: message });
	});

	it('puts an invalid pattern in a condition step at its condition', () => {
		const step = newAction('condition');
		const condition = newCondition('text');
		condition.op = 'matches';
		condition.value = '(a';
		if (step.type === 'condition') step.conditions = newGroup('all', [condition]);
		const stepped = newModel();
		stepped.actions = [step, newAction('hide')];
		const invalid = failed(422, "invalid pattern '(a': missing ) at position 2", {
			code: 'pattern_invalid',
			params: { pattern: '(a', detail: 'missing ) at position 2' }
		});
		const message = m.reason_pattern_invalid({ pattern: '(a', detail: 'missing ) at position 2' });
		expect(saveErrors(invalid, stepped)).toEqual({
			byKey: { [condition.key]: message },
			general: null
		});
	});

	it("says a value templates do not know in the user's language, at its action", () => {
		// The API's own message has a code and names its place.
		const params = { at: 'actions[0]', value: 'contct', known: ['contact', 'title'] };
		const detail = "actions[0]: unknown value contct; templates know 'contact', 'title'";
		const refused = failed(422, detail, { code: 'template_unknown_value_at', params });
		const said = saveErrors(refused, model);
		expect(said.general).toBeNull();
		expect(Object.keys(said.byKey)).toEqual([model.actions[0].key]);
		const message = said.byKey[model.actions[0].key];
		expect(message).toContain('contct');
		expect(message).not.toContain('unknown value');
		expect(message).toContain('field.<key>');
	});
});

describe('steps of a rule', () => {
	const HOOK = ID(900);
	const stepsDefinition: ApiDefinition = {
		name: 'Invoices',
		priority: 100,
		triggers: ['ingest'],
		date: null,
		conditions: {
			all: [{ field: 'channel', op: 'is', value: 'api', field_id: null, case_sensitive: false }],
			not: false
		},
		actions: [
			{
				type: 'ask_webhook',
				name: 'flow',
				webhook_id: HOOK,
				timeout_seconds: 120,
				missing: 'yellow'
			},
			{
				type: 'condition',
				conditions: {
					any: [
						{
							field: 'step',
							op: 'is',
							value: true,
							path: 'flow.paid',
							field_id: null,
							case_sensitive: false
						},
						{
							field: 'step',
							op: 'gt',
							value: 12.5,
							path: 'flow.amount',
							field_id: null,
							case_sensitive: false
						}
					],
					not: false
				}
			},
			{ type: 'add_tags', tag_ids: [ID(1)] }
		]
	};

	it('gives asking and condition steps back unchanged', () => {
		const model = fromApi(stepsDefinition);
		const condition = model.actions[1];
		expect(condition.type === 'condition' && condition.conditions.kind).toBe('group');
		expect(toApi(model)).toEqual(stepsDefinition);
	});

	it('asks for the conditions of a step an update emptied before the rule is saved again', () => {
		const [ask, , tags] = stepsDefinition.actions;
		const emptied: ApiDefinition = {
			...stepsDefinition,
			actions: [ask, { type: 'condition', conditions: null }, tags]
		};
		expect(conditionsDropped(emptied)).toBe(true);
		expect(conditionsDropped(stepsDefinition)).toBe(false);
		expect(conditionsDropped({ ...stepsDefinition, conditions: null })).toBe(true);
		const model = fromApi(emptied);
		const step = model.actions[1];
		if (step.type !== 'condition') throw new Error('step');
		expect(step.conditions.items).toEqual([]);
		expect(validate(model, FIELDS)[step.conditions.key]).toEqual({ code: 'group_empty' });
	});

	it('runs a rule that asks on arrival only', () => {
		const model = fromApi(stepsDefinition);
		expect(validate(model, FIELDS)).toEqual({});
		model.triggers = ['change', 'ingest'];
		expect(validate(model, FIELDS).triggers).toEqual({ code: 'triggers_ask' });
	});

	it('checks names, times and what a condition step looks at', () => {
		const model = fromApi(stepsDefinition);
		const [ask, condition] = model.actions;
		if (ask.type !== 'ask_webhook' || condition.type !== 'condition') throw new Error('steps');
		ask.timeout_seconds = 10;
		expect(validate(model, FIELDS)[ask.key]).toMatchObject({ code: 'timeout' });
		ask.timeout_seconds = 60;
		ask.name = 'Flow';
		const problems = validate(model, FIELDS);
		expect(problems[ask.key]).toEqual({ code: 'step_name' });
		const [first, second] = conditionsOf(condition.conditions);
		expect(problems[first.key]).toEqual({ code: 'step_unknown' });
		second.path = 'flow..amount';
		expect(validate(model, FIELDS)[second.key]).toEqual({ code: 'path' });
	});

	it('wants a number where a step condition compares with one, not an emptied field', () => {
		const model = fromApi(stepsDefinition);
		const [ask, condition] = model.actions;
		if (ask.type !== 'ask_webhook' || condition.type !== 'condition') throw new Error('steps');
		const [first] = conditionsOf(condition.conditions);
		first.path = `${ask.name}.total`;
		first.op = 'is';
		first.value = 7;
		expect(validate(model, FIELDS)[first.key]).toBeUndefined();
		// The emptied number field: still a number by its kind, and none.
		first.value = NaN;
		expect(validate(model, FIELDS)[first.key]).toEqual({ code: 'number' });
	});

	it('lets no step follow the one that trashes, however far on', () => {
		const model = newModel();
		model.name = 'x';
		model.triggers = ['ingest'];
		const [trash, hide, again] = [newAction('trash'), newAction('hide'), newAction('hide')];
		model.actions = [trash, hide, again];
		const problems = validate(model, FIELDS);
		expect(problems[trash.key]).toBeUndefined();
		expect(problems[hide.key]).toEqual({ code: 'after_trash' });
		expect(problems[again.key]).toEqual({ code: 'after_trash' });
	});

	it('checks the day and the note of the step that sets the resubmission', () => {
		const model = newModel();
		model.name = 'x';
		model.triggers = ['ingest'];
		const step = newAction('set_resubmission');
		if (step.type !== 'set_resubmission') throw new Error('a resubmission step');
		model.actions = [step];
		expect(validate(model, FIELDS)[step.key]).toBeUndefined();
		step.note = 'n'.repeat(LIMITS.text);
		expect(validate(model, FIELDS)[step.key]).toBeUndefined();
		step.note = 'n'.repeat(LIMITS.text + 1);
		expect(validate(model, FIELDS)[step.key]).toEqual({
			code: 'text_long',
			params: { max: LIMITS.text }
		});
		step.note = '';
		step.date = { ...step.date, base: 'field', field_id: null };
		expect(validate(model, FIELDS)[step.key]).toEqual({ code: 'field' });
		step.date = { ...step.date, base: 'field', field_id: ID(101) };
		expect(validate(model, FIELDS)[step.key]).toEqual({ code: 'field' });
		step.date = { ...step.date, base: 'field', field_id: ID(105) };
		expect(validate(model, FIELDS)[step.key]).toBeUndefined();
	});

	it('wants an action besides conditions, and a step name once', () => {
		const model = newModel();
		model.name = 'x';
		model.triggers = ['ingest'];
		model.actions = [newAction('condition')];
		expect(validate(model, FIELDS).actions).toEqual({ code: 'actions_none' });
		const one = newAction('ask_webhook');
		const two = newAction('ask_webhook');
		for (const step of [one, two]) {
			if (step.type === 'ask_webhook') Object.assign(step, { name: 'flow', webhook_id: HOOK });
		}
		model.actions = [one, two];
		expect(validate(model, FIELDS)[two.key]).toEqual({ code: 'twice' });
	});

	it('names the field a step counts a resubmission from, and puts its 404 at the step', () => {
		const step = newAction('set_resubmission');
		if (step.type !== 'set_resubmission') throw new Error('a resubmission step');
		expect(referencedIds(step)).toEqual([]);
		step.date = { ...step.date, base: 'field', field_id: ID(105) };
		expect(referencedIds(step)).toEqual([ID(105)]);
		const model = newModel();
		model.actions = [step];
		const gone = failed(404, `field ${ID(105)} not found`, {
			code: 'not_found',
			params: { kind: 'field', id: ID(105) }
		});
		expect(saveErrors(gone, model).byKey).toEqual({ [step.key]: m.rule_error_missing() });
	});

	it('names no id for the steps that refer to none', () => {
		for (const type of ['set_title', 'force_review', 'hide', 'trash'] as const) {
			expect(referencedIds(newAction(type))).toEqual([]);
		}
	});

	it('names the webhook a step asks and the ids its conditions name', () => {
		const model = fromApi(stepsDefinition);
		expect(referencedIds(model.actions[0])).toEqual([HOOK]);
		const condition = newAction('condition');
		if (condition.type === 'condition') {
			condition.conditions.items = [{ ...newCondition('contact'), value: ID(5) }];
		}
		expect(referencedIds(condition)).toEqual([ID(5)]);
	});

	it('names the persons a notification names, not the editors it leaves to the space', () => {
		const [users, editors] = ['users', 'editors'].map((recipients) =>
			fromApi(
				definition({ all: [], not: false }, [
					{
						type: 'notify',
						recipients,
						user_ids: recipients === 'users' ? [ID(20)] : [],
						title: 'T',
						text: ''
					}
				] as ApiDefinition['actions'])
			)
		);
		expect(referencedIds(users.actions[0])).toEqual([ID(20)]);
		expect(referencedIds(editors.actions[0])).toEqual([]);
	});

	it('does not count the persons kept while the editors are chosen, and counts them again', () => {
		const model = fromApi(
			definition({ all: [], not: false }, [
				{ type: 'notify', recipients: 'users', user_ids: [ID(20)], title: 'T', text: '' }
			])
		);
		const action = model.actions[0];
		if (action.type !== 'notify') throw new Error('a notification');
		action.recipients = 'editors';
		expect(action.user_ids).toEqual([ID(20)]);
		expect(referencedIds(action)).toEqual([]);
		// A refused person is no problem of a notification that does not name them.
		const gone = failed(404, `user ${ID(20)} not found`, {
			code: 'not_found',
			params: { kind: 'user', id: ID(20) }
		});
		expect(saveErrors(gone, model).byKey).toEqual({});
		action.recipients = 'users';
		expect(referencedIds(action)).toEqual([ID(20)]);
		expect(saveErrors(gone, model).byKey).toEqual({ [action.key]: m.rule_error_missing() });
	});
});

describe('a field value as a template', () => {
	const field = (id: number) => FIELDS.find((entry) => entry.id === ID(id))!;

	it('tells a template from a fixed value by the field type', () => {
		expect(isTemplated(field(101), 'plain')).toBe(true);
		expect(isTemplated(field(103), '12.50')).toBe(false);
		expect(isTemplated(field(103), '12,50 €')).toBe(true);
		expect(isTemplated(field(104), { amount: '1', currency: 'EUR' })).toBe(false);
		expect(isTemplated(field(104), '12.50 EUR')).toBe(true);
		expect(isTemplated(field(105), '2026-03-15')).toBe(false);
		expect(isTemplated(field(105), '2026-02-30')).toBe(true);
		expect(isTemplated(field(106), false)).toBe(false);
		expect(isTemplated(field(107), 'yearly')).toBe(false);
		expect(isTemplated(field(107), '{% if x %}yearly{% endif %}')).toBe(true);
		expect(isTemplated(field(102), 'https://example.org/{{ filename }}')).toBe(true);
	});

	it('turns a fixed value into the text of a template and back', () => {
		expect(asTemplate({ amount: '12.50', currency: 'EUR' })).toBe('12.50 EUR');
		expect(asTemplate({ amount: '', currency: 'EUR' })).toBe('');
		expect(asTemplate({ start: '2026-07-01', end: '2026-09-30' })).toBe('2026-Q3');
		expect(asTemplate(false)).toBe('false');
		expect(asFixed(field(104), '12.50 EUR')).toEqual({ amount: '12.50', currency: 'EUR' });
		expect(asFixed(field(104), '{{ x }}')).toEqual({ amount: '', currency: 'EUR' });
		expect(asFixed(field(108), '2026-Q3')).toEqual({ start: '2026-07-01', end: '2026-09-30' });
		expect(asFixed(field(106), 'false')).toBe(false);
		expect(asFixed(field(106), '{{ x }}')).toBe(true);
		expect(asFixed(field(103), '7')).toBe('7');
		expect(asFixed(field(103), '7 Stück')).toBe('');
		// A day the calendar has, as the date field shows it; another is none.
		expect(asFixed(field(105), '20260315')).toBe('2026-03-15');
		expect(asFixed(field(105), '2026-02-30')).toBe('');
	});

	it('sends the value, not how the builder edits it', () => {
		const model = newModel();
		model.name = 'x';
		model.actions = [
			{ ...newAction('set_field'), field_id: ID(103), value: '{{ x }}', templated: true } as never
		];
		expect(toApi(model).actions).toEqual([
			{ type: 'set_field', field_id: ID(103), value: '{{ x }}' }
		]);
	});
});

describe('the trigger date', () => {
	const date = (changes: Partial<RuleModel['date']>): RuleModel['date'] => ({
		...newDate(),
		...changes
	});

	it('goes to the API with the rule and comes back unchanged', () => {
		const model = newModel();
		model.triggers = ['date', 'change'];
		model.date = date({ base: 'field', fieldId: ID(108), bound: 'end', endOf: 'quarter' });
		const out = toApi(model);
		expect(out.triggers).toEqual(['change', 'date']);
		expect(out.date).toEqual({
			base: 'field',
			field_id: ID(108),
			bound: 'end',
			shift: { count: -14, unit: 'days' },
			end_of: 'quarter'
		});
		expect(toApi(fromApi(out as ApiDefinition))).toEqual(out);
		const after = toApi({ ...model, date: date({ direction: 'after', count: 2, unit: 'years' }) });
		expect(after.date?.shift).toEqual({ count: 2, unit: 'years' });
		expect(toApi({ ...model, date: date({ direction: 'on' }) }).date?.shift).toBeNull();
	});

	it('keeps its shift while on the day, and is not sent without the trigger', () => {
		const read = fromApi({ ...toApi(newModel()), date: { base: 'added' } } as ApiDefinition);
		expect(read.date).toMatchObject({ base: 'added', direction: 'on', count: 14, unit: 'days' });
		const model = newModel();
		model.date = date({ base: 'added' });
		expect(toApi(model).date).toBeNull();
	});

	it('needs a date or period field, of a period its start or end, and a shift in bounds', () => {
		const model = newModel();
		model.actions = [newAction('force_review')];
		model.triggers = ['date'];
		const check = (changes: Partial<RuleModel['date']>) => {
			model.date = date(changes);
			return validate(model, FIELDS).date;
		};
		expect(check({})).toBeUndefined();
		expect(check({ base: 'field' })).toEqual({ code: 'field' });
		expect(check({ base: 'field', fieldId: ID(101) })).toEqual({ code: 'field' });
		expect(check({ base: 'field', fieldId: ID(108) })).toEqual({ code: 'field' });
		expect(check({ base: 'field', fieldId: ID(105), bound: 'end' })).toEqual({ code: 'field' });
		expect(check({ base: 'field', fieldId: ID(108), bound: 'start' })).toBeUndefined();
		expect(check({ count: 0 })).toEqual({ code: 'shift', params: { max: 100_000 } });
		expect(check({ count: 100_001 })).toEqual({ code: 'shift', params: { max: 100_000 } });
		expect(check({ count: 0, direction: 'on' })).toBeUndefined();
		model.triggers = ['change'];
		expect(check({ base: 'field' })).toBeUndefined();
	});

	it('checks a notification: persons when chosen, at most 20 of them, and a title', () => {
		const model = newModel();
		const action = newAction('notify');
		if (action.type !== 'notify') throw new Error('a notification');
		model.actions = [action];
		const check = (changes: Partial<typeof action>) => {
			Object.assign(action, { title: 'Term' }, changes);
			return validate(model, FIELDS)[action.key];
		};
		const persons = (count: number) => Array.from({ length: count }, (_, i) => ID(i + 1));
		expect(check({})).toBeUndefined();
		expect(check({ recipients: 'users', user_ids: [] })).toEqual({ code: 'list' });
		expect(check({ recipients: 'users', user_ids: persons(1) })).toBeUndefined();
		expect(check({ recipients: 'users', user_ids: persons(20) })).toBeUndefined();
		expect(check({ recipients: 'users', user_ids: persons(21) })).toEqual({
			code: 'list_long',
			params: { max: 20 }
		});
		expect(check({ recipients: 'editors', user_ids: [], title: '' })).toEqual({ code: 'value' });
		expect(check({ title: 'x'.repeat(500) })).toBeUndefined();
		expect(check({ title: 'x'.repeat(501) })).toEqual({ code: 'text_long', params: { max: 500 } });
	});

	it('is no trigger of a rule that asks a webhook', () => {
		const model = newModel();
		model.triggers = ['ingest', 'date'];
		model.actions = [{ ...newAction('ask_webhook'), name: 'flow', webhook_id: ID(900) } as never];
		expect(validate(model, FIELDS).triggers).toEqual({ code: 'triggers_ask' });
	});
});
