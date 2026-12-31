// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it } from 'vitest';
import {
	ACTION_TYPES,
	FIELD_TYPE_OPERATORS,
	CONDITION_FIELD_OPERATORS,
	CONDITION_FIELDS,
	checkCondition,
	LIMITS,
	MAX_SHIFT,
	asFixed,
	asksBefore,
	asTemplate,
	isTemplated,
	canAddGroup,
	changeField,
	changeConditionField,
	changeOperator,
	conditionsDropped,
	conditionsOf,
	fromApi,
	isPlainNumber,
	newAction,
	newCondition,
	newGroup,
	newDate,
	newModel,
	plainNumber,
	referencedIds,
	CHANNELS,
	MISSING,
	TRIGGERS,
	UNITS,
	toApi,
	validate,
	type ApiCondition,
	type ApiDefinition,
	type ApiGroup,
	type ConditionNode,
	type GroupNode,
	type SetFieldNode,
	type RuleModel
} from './model.ts';
import { TIMEOUT } from '#lib/tasks.ts';
import cases from './check-cases.json';
import { cond, ID, fieldCondition, definition, FIELDS } from '#lib/testing/rules.ts';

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
	fieldCondition(107, 'in', ['monthly', 'yearly']),
	cond('fact', 'is', 'DE00 1234', { fact_kind: 'iban' }),
	cond('step', 'is', 'true', { path: 'accounting.paid' })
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

/** `api` read into the model and given back; what a condition leaves out there is null. */
function throughModel(api: ApiDefinition): ApiDefinition {
	const whole = (item: ApiCondition | ApiGroup): ApiCondition | ApiGroup => {
		if ('field' in item) return { path: null, fact_kind: null, ...item };
		return 'all' in item
			? { ...item, all: item.all.map(whole) }
			: { ...item, any: item.any.map(whole) };
	};
	const back = toApi(fromApi(api));
	return { ...back, conditions: whole(back.conditions) as ApiGroup };
}

describe('the rule model', () => {
	it('gives every condition and action back unchanged', () => {
		const api = definition({ all: EVERY_CONDITION, not: false }, EVERY_ACTION);
		expect(throughModel(api)).toEqual(api);
	});

	it('keeps repeated values of a list', () => {
		const api = definition({
			all: [cond('channel', 'in', ['web', 'web']), cond('tags', 'in', [ID(4), ID(4)])],
			not: false
		});
		expect(throughModel(api)).toEqual(api);
	});

	it('keeps nesting, negation and limits unchanged', () => {
		const deep = definition(nested(LIMITS.depth, [cond('channel', 'is', 'api')]));
		expect(throughModel(deep)).toEqual(deep);
		const many = definition(
			{
				any: Array.from({ length: LIMITS.conditions }, (_, n) => cond('text', 'contains', `t${n}`)),
				not: false
			},
			EVERY_ACTION
		);
		const model = fromApi(many);
		expect(conditionsOf(model.conditions)).toHaveLength(LIMITS.conditions);
		expect(throughModel(many)).toEqual(many);
		expect(validate(model, FIELDS)).toEqual({});
	});

	it('round-trips references to deleted things as they are', () => {
		const api = definition({ all: [cond('contact', 'is', ID(999))], not: false }, [
			{ type: 'add_tags', tag_ids: [ID(998)] }
		]);
		expect(throughModel(api)).toEqual(api);
	});

	it('sorts triggers and tags as the API does, and drops the keys', () => {
		const model = newModel();
		model.name = 'Tax';
		model.triggers = ['ingest', 'change'];
		model.actions.push(newAction('add_tags', { tag_ids: [ID(5), ID(4)] }));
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
		condition.value = [ID(1), ID(2)];
		changeOperator(condition, 'is', FIELDS);
		expect(condition.value).toBe(ID(1));
		changeOperator(condition, 'present', FIELDS);
		expect(condition.value).toBeNull();
		const text: ConditionNode = { ...newCondition('text'), value: 'x', caseSensitive: true };
		changeOperator(text, 'matches', FIELDS);
		changeOperator(text, 'contains', FIELDS);
		expect([text.value, text.caseSensitive]).toEqual(['x', false]);
	});

	it('stops groups at the depth limit', () => {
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
		model.priority = LIMITS.priorityMax + 1;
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

	it('takes groups as deep as the limit and no deeper, in the head and in a condition step', () => {
		const found = (depth: number) => {
			const deep = nested(depth, [cond('channel', 'is', 'api')]);
			const model = fromApi(definition(deep, [{ type: 'condition', conditions: deep }]));
			const problems = validate(model, FIELDS);
			return [problems[model.conditions.key], problems[model.actions[0].key]];
		};
		expect(found(LIMITS.depth)).toEqual([undefined, undefined]);
		const tooDeep = { code: 'depth', params: { max: LIMITS.depth } };
		expect(found(LIMITS.depth + 1)).toEqual([tooDeep, tooDeep]);
	});

	const VALUES: [Partial<ConditionNode>, string | undefined][] = [
		[{ field: 'text', op: 'contains', value: '  ' }, 'value'],
		[{ field: 'text', op: 'matches', value: 'x'.repeat(LIMITS.pattern + 1) }, 'text_long'],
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
		[{ field: 'field', op: 'is', value: 'x'.repeat(LIMITS.text + 1), fieldId: ID(101) }, undefined],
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
		[{ field: 'folder_filename', op: 'matches', value: 'x'.repeat(LIMITS.pattern + 1) }, undefined],
		[{ field: 'folder_filename', op: 'ends_with', value: '' }, 'value'],
		[{ field: 'folder', op: 'is', value: '' }, 'choose']
	];
	it.each(VALUES)('checks a value by its field and field type: %o', (change, code) => {
		const model = newModel();
		const condition = { ...newCondition(), ...change } as ConditionNode;
		model.conditions.items = [condition];
		expect(problems(model)[condition.key]).toBe(code);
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
		const space = newAction('set_space', { space_id: ID(10) });
		const title = newAction('set_title', { template: '' });
		const first = newAction('set_contact', { contact_id: ID(1) });
		const second = newAction('set_contact', { contact_id: ID(2) });
		const tags = newAction('add_tags');
		model.actions = [space, title, first, second, tags];
		expect(problems(model)).toEqual({
			[title.key]: 'value',
			[second.key]: 'twice',
			[tags.key]: 'list'
		});
	});

	it('knows of every kind of step whether it may stand twice', () => {
		expect(cases.steps_twice.map(({ value }) => value.type)).toEqual(ACTION_TYPES);
	});

	// The cases the core is checked with too (`backend/tests/unit/test_rule_checks_web.py`).
	it.each(cases.steps_twice)('takes the same step twice as the core does: %o', (step) => {
		const tags = { type: 'add_tags', tag_ids: [ID(4)] };
		const rule = (...steps: unknown[]) => {
			const always = { all: [cond('channel', 'is', 'api')], not: false };
			const api = definition(always, [tags, ...steps] as ApiDefinition['actions']);
			return problems(fromApi({ ...api, triggers: ['ingest'] }));
		};
		expect(rule(step.value)).toEqual({});
		expect(Object.keys(rule(step.value, step.value)).length === 0).toBe(step.accepted);
	});

	const FIELD_VALUES: [string, SetFieldNode['value'], boolean | undefined, string | undefined][] = [
		// A fixed value by its type; text another type cannot hold as JSON is a template.
		[ID(104), { amount: '1', currency: 'eur' }, undefined, 'amount'],
		[ID(104), '{{ steps.erp.total }} EUR', undefined, undefined],
		[ID(104), '  ', undefined, 'value'],
		[ID(103), '12,50', undefined, undefined],
		[ID(103), '12,50', false, 'number'],
		[ID(105), '15.03.2026', undefined, undefined],
		[ID(105), '15.03.2026', false, 'date'],
		[ID(107), '{{ steps.erp.state }}', undefined, undefined],
		[ID(107), 'x'.repeat(LIMITS.text + 1), true, 'text_long'],
		[ID(106), 'ja', true, undefined]
	];
	it.each(FIELD_VALUES)(
		'checks the value of the field %s, %o, as a template (%s) or as a fixed value',
		(field_id, value, templated, code) => {
			const model = newModel();
			const action = newAction('set_field', { field_id, value, templated });
			model.actions = [action];
			expect(problems(model)[action.key]).toBe(code);
		}
	);

	it('takes a topic like a contact: one value', () => {
		const model = newModel();
		model.name = 'x';
		model.conditions.items = [{ ...newCondition('topic'), value: ID(5) }];
		expect(model.conditions.items[0]).toMatchObject({ op: 'is' });
		const topic = newAction('set_topic');
		model.actions = [topic];
		expect(problems(model)).toEqual({ [topic.key]: 'choose' });
		expect(referencedIds({ ...topic, topic_id: ID(6) })).toEqual([ID(6)]);
		expect(referencedIds(model.conditions.items[0] as never)).toEqual([ID(5)]);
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
							value: '12.5',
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

	it('writes the number a step condition compares with as text', () => {
		const saved = (op: 'is' | 'in', value: number | (number | string)[]): ApiDefinition => ({
			...stepsDefinition,
			actions: [
				{
					type: 'condition',
					conditions: {
						all: [
							{
								field: 'step',
								op,
								value,
								path: 'flow.amount',
								field_id: null,
								case_sensitive: false
							}
						],
						not: false
					}
				}
			]
		});
		const read = (definition: ApiDefinition) => {
			const [step] = fromApi(definition).actions;
			const [item] = step.type === 'condition' ? step.conditions.items : [];
			return item?.kind === 'condition' ? item.value : undefined;
		};
		expect(read(saved('is', 12.5))).toBe('12.5');
		expect(read(saved('in', [7, 'x']))).toEqual(['7', 'x']);
	});

	it.each([
		['12.5', '12.5'],
		['12.', '12'],
		['.5', '0.5'],
		['+3', '3'],
		['-0.50', '-0.50'],
		['12345678901234567.25', '12345678901234567.25'],
		['-', ''],
		['', ''],
		['1e5', '']
	])('reads the typed number %j as %j', (typed, number) => {
		expect(plainNumber(typed)).toBe(number);
		if (number) expect(isPlainNumber(number)).toBe(true);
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
		first.value = '7';
		expect(validate(model, FIELDS)[first.key]).toBeUndefined();
		first.value = plainNumber('-');
		expect(validate(model, FIELDS)[first.key]).toBeDefined();
		first.op = 'gt';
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

	it('counts the characters of its texts as the API does, an emoji as one', () => {
		const model = newModel();
		model.conditions.items = [{ ...newCondition('channel'), value: 'web' }];
		const title = newAction('set_title');
		const resubmission = newAction('set_resubmission');
		model.actions = [title, resubmission];
		const write = (more: number) => {
			model.name = '😀'.repeat(LIMITS.name + more);
			title.template = '😀'.repeat(LIMITS.text + more);
			resubmission.note = '😀'.repeat(LIMITS.text + more);
		};
		write(0);
		expect(validate(model, FIELDS)).toEqual({});
		write(1);
		expect(validate(model, FIELDS)).toEqual({
			name: { code: 'name_long', params: { max: LIMITS.name } },
			[title.key]: { code: 'text_long', params: { max: LIMITS.text } },
			[resubmission.key]: { code: 'text_long', params: { max: LIMITS.text } }
		});
	});

	it('checks the day and the note of the step that sets the resubmission', () => {
		const model = newModel();
		model.name = 'x';
		model.triggers = ['ingest'];
		const step = newAction('set_resubmission');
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
		const [one, two] = [1, 2].map(() =>
			newAction('ask_webhook', { name: 'flow', webhook_id: HOOK })
		);
		model.actions = [one, two];
		expect(validate(model, FIELDS)[two.key]).toEqual({ code: 'twice' });
	});

	it('offers a step the answers of those before it, a name taken twice once', () => {
		const model = newModel();
		model.actions = ['flow', 'flow', 'later'].map((name) => newAction('ask_webhook', { name }));
		expect([0, 1, 2, 3].map((index) => asksBefore(model, index))).toEqual([
			[],
			['flow'],
			['flow'],
			['flow', 'later']
		]);
	});

	it('names the field a step counts a resubmission from', () => {
		const step = newAction('set_resubmission');
		expect(referencedIds(step)).toEqual([]);
		step.date = { ...step.date, base: 'field', field_id: ID(105) };
		expect(referencedIds(step)).toEqual([ID(105)]);
	});

	it('names no id for the steps that refer to none', () => {
		for (const type of ['set_title', 'force_review', 'hide', 'trash'] as const) {
			expect(referencedIds(newAction(type))).toEqual([]);
		}
	});

	it('names the webhook a step asks and the ids its conditions name', () => {
		const model = fromApi(stepsDefinition);
		expect(referencedIds(model.actions[0])).toEqual([HOOK]);
		const named = { ...newCondition('contact'), value: ID(5) };
		const condition = newAction('condition', { conditions: newGroup('all', [named]) });
		expect(referencedIds(condition)).toEqual([ID(5)]);
	});
});

describe('a notification', () => {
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
					user_ids: Array.from({ length: LIMITS.notifyUsers + 1 }, (_, i) => ID(i + 1)),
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
		action.recipients = 'users';
		expect(referencedIds(action)).toEqual([ID(20)]);
	});

	it('checks a notification: persons when chosen, not too many of them, and a title', () => {
		const model = newModel();
		const action = newAction('notify');
		model.actions = [action];
		const check = (changes: Partial<typeof action>) => {
			Object.assign(action, { title: 'Term' }, changes);
			return validate(model, FIELDS)[action.key];
		};
		const persons = (count: number) => Array.from({ length: count }, (_, i) => ID(i + 1));
		expect(check({})).toBeUndefined();
		expect(check({ recipients: 'users', user_ids: [] })).toEqual({ code: 'list' });
		expect(check({ recipients: 'users', user_ids: persons(1) })).toBeUndefined();
		expect(check({ recipients: 'users', user_ids: persons(LIMITS.notifyUsers) })).toBeUndefined();
		expect(check({ recipients: 'users', user_ids: persons(LIMITS.notifyUsers + 1) })).toEqual({
			code: 'list_long',
			params: { max: LIMITS.notifyUsers }
		});
		expect(check({ recipients: 'editors', user_ids: [], title: '' })).toEqual({ code: 'value' });
		expect(check({ title: 'x'.repeat(LIMITS.text) })).toBeUndefined();
		expect(check({ title: 'x'.repeat(LIMITS.text + 1) })).toEqual({
			code: 'text_long',
			params: { max: LIMITS.text }
		});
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
			newAction('set_field', { field_id: ID(103), value: '{{ x }}', templated: true })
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
		expect(check({ count: 0 })).toEqual({ code: 'shift', params: { max: MAX_SHIFT } });
		expect(check({ count: MAX_SHIFT + 1 })).toEqual({ code: 'shift', params: { max: MAX_SHIFT } });
		expect(check({ count: 0, direction: 'on' })).toBeUndefined();
		model.triggers = ['change'];
		expect(check({ base: 'field' })).toBeUndefined();
	});

	it('is no trigger of a rule that asks a webhook', () => {
		const model = newModel();
		model.triggers = ['ingest', 'date'];
		model.actions = [newAction('ask_webhook', { name: 'flow', webhook_id: ID(900) })];
		expect(validate(model, FIELDS).triggers).toEqual({ code: 'triggers_ask' });
	});
});

const without = (condition: ConditionNode) => ({ ...condition, key: '' });

describe('a condition moved to another subject', () => {
	const SUBJECTS = [...CONDITION_FIELDS, 'step'] as const;

	it.each(SUBJECTS)('holds nothing of what it held as %s', (from) => {
		for (const to of SUBJECTS) {
			const condition: ConditionNode = {
				...newCondition(from),
				value: 'old',
				fieldId: ID(101),
				caseSensitive: true,
				path: 'flow.total',
				factKind: 'iban'
			};
			changeConditionField(condition, to, FIELDS);
			expect(without(condition), to).toEqual(without(newCondition(to)));
		}
	});

	it('keeps a fitting comparison for another field, the case only of a pattern', () => {
		const condition: ConditionNode = {
			...newCondition('field'),
			fieldId: ID(101),
			op: 'contains',
			caseSensitive: true
		};
		changeField(condition, ID(101), FIELDS);
		expect([condition.op, condition.caseSensitive]).toEqual(['contains', false]);
	});

	it('empties a value of another shape when the comparison changes', () => {
		const fields = [{ id: 'p', data_type: 'period', choices: [] }] as const;
		const condition: ConditionNode = {
			...newCondition('field'),
			fieldId: 'p',
			op: 'gt',
			value: '2026-01-01'
		};
		changeOperator(condition, 'is', fields);
		expect(condition.value).toEqual({ start: '', end: '' });
	});
});

describe('a rule before it is saved', () => {
	const found = (change: (model: RuleModel) => void, key: string) => {
		const model = newModel();
		model.name = 'x';
		model.conditions.items = [{ ...newCondition('channel'), value: 'web' }];
		model.actions = [newAction('hide')];
		change(model);
		return validate(model, FIELDS)[key]?.code;
	};
	const many = <T>(count: number, make: (n: number) => T) =>
		Array.from({ length: count }, (_, n) => make(n));

	it('starts to run on new and changed documents, a question without answer flags red', () => {
		expect(newModel().triggers).toEqual(['ingest', 'change']);
		expect(newAction('ask_webhook').missing).toBe('red');
	});

	it.each([
		['name', 'name_long', (m: RuleModel) => (m.name = 'x'.repeat(LIMITS.name + 1))],
		['name', undefined, (m: RuleModel) => (m.name = 'x'.repeat(LIMITS.name))],
		['priority', 'priority', (m: RuleModel) => (m.priority = 1.5)],
		['priority', 'priority', (m: RuleModel) => (m.priority = -1)],
		[
			'actions',
			'actions_many',
			(m: RuleModel) => (m.actions = many(LIMITS.actions + 1, () => newAction('force_review')))
		],
		[
			'actions',
			undefined,
			(m: RuleModel) => (m.actions = many(LIMITS.actions, () => newAction('force_review')))
		]
	])('checks the %s of a rule: %s', (key, code, change) => {
		expect(found(change, key)).toBe(code);
	});

	it('takes a question to a webhook only of a rule that runs on new documents alone', () => {
		const ask = (triggers: RuleModel['triggers']) =>
			found((m) => {
				m.triggers = triggers;
				m.actions = [newAction('ask_webhook', { name: 'erp', webhook_id: ID(900) })];
			}, 'triggers');
		expect([ask(['ingest']), ask(['change'])]).toEqual([undefined, 'triggers_ask']);
	});

	it('counts the conditions of the steps with those of the head', () => {
		const model = newModel();
		model.conditions.items = many(LIMITS.conditions, () => newCondition('channel'));
		model.actions = [newAction('condition')];
		expect(validate(model, FIELDS)[model.conditions.key]?.code).toBe('conditions_many');
	});

	it.each([
		['set_space', () => newAction('set_space'), 'choose'],
		['set_contact', () => newAction('set_contact'), 'choose'],
		['set_document_type', () => newAction('set_document_type'), 'choose'],
		['send_webhook', () => newAction('send_webhook'), 'choose'],
		['ask_webhook', () => newAction('ask_webhook', { name: 'erp' }), 'choose'],
		[
			'a question that waits too long',
			() =>
				newAction('ask_webhook', {
					name: 'erp',
					webhook_id: ID(900),
					timeout_seconds: TIMEOUT.max + 1
				}),
			'timeout'
		],
		[
			'too many tags',
			() => newAction('add_tags', { tag_ids: many(LIMITS.list + 1, ID) }),
			'list_long'
		]
	])('says what %s lacks', (_, make, code) => {
		const action = make();
		expect(found((m) => (m.actions = [action]), action.key)).toBe(code);
	});

	it.each([
		['one field', () => newAction('set_field', { field_id: ID(101), value: 'a' }), 'twice'],
		['one webhook', () => newAction('send_webhook', { webhook_id: ID(900) }), 'twice'],
		['the check by a person', () => newAction('force_review', { reason: 'x' }), undefined]
	])('takes %s a second time as far as it may', (_, make, code) => {
		const [first, second] = [make(), make()];
		expect(found((m) => (m.actions = [first, second]), second.key)).toBe(code);
	});

	it.each([
		['mail_keyword', 'is', 'two words', 'value'],
		['channel', 'in', many(LIMITS.list + 1, () => 'web'), 'list_long'],
		['step', 'gt', 'much', 'number'],
		['step', 'contains', '', 'value']
	] as const)('checks a condition on %s %s', (field, op, value, code) => {
		const condition = {
			...newCondition(field),
			op,
			value,
			path: field === 'step' ? 'flow.total' : null
		} as ConditionNode;
		expect(checkCondition(condition, FIELDS, ['flow'])?.code).toBe(code);
	});

	it('takes a currency of three letters only', () => {
		const condition: ConditionNode = {
			...newCondition('field'),
			fieldId: ID(104),
			op: 'gt',
			value: { amount: '1', currency: 'EU' }
		};
		expect(checkCondition(condition, FIELDS)?.code).toBe('amount');
	});

	it('keeps a choice with markup as the choice it is, a negative amount as an amount', () => {
		const choice = { id: 'c', data_type: 'choice', choices: ['{{x}}'] } as const;
		expect(isTemplated(choice, '{{x}}')).toBe(false);
		const amount = { id: 'a', data_type: 'amount', choices: [] } as const;
		expect(asFixed(amount, '-5.50 EUR')).toEqual({ amount: '-5.50', currency: 'EUR' });
	});
});

describe('a group in a condition step', () => {
	it('takes another group only as deep as one of the head', () => {
		let inner = newGroup('all', [newCondition('step')]);
		const chain = [inner];
		while (chain.length < LIMITS.depth) {
			inner = newGroup('any', [chain[0]]);
			chain.unshift(inner);
		}
		const model = newModel();
		model.actions = [newAction('condition', { conditions: chain[0] })];
		expect(canAddGroup(model, chain[0])).toBe(true);
		expect(canAddGroup(model, chain[chain.length - 1])).toBe(false);
	});
});

describe('what the builder offers', () => {
	it('is every choice the API has, in this order', () => {
		expect(CHANNELS).toEqual(['web', 'api', 'migration', 'mail', 'folder']);
		expect(TRIGGERS).toEqual(['ingest', 'change', 'date']);
		expect(UNITS).toEqual(['days', 'weeks', 'months', 'years']);
		expect(MISSING).toEqual(['red', 'yellow', 'continue']);
	});

	it('knows the ids a condition on a relation or on any group of tags names', () => {
		for (const field of ['relation', 'contact_group', 'document_type_group'] as const) {
			expect(referencedIds({ ...newCondition(field), value: ID(7) }), field).toEqual([ID(7)]);
		}
	});
});
