import { describe, expect, it } from 'vitest';
import { describeError } from '#lib/errors.ts';
import { m } from '#lib/paraglide/messages.js';
import type { ReasonCode } from '#lib/reasons.ts';
import { missing, refusal } from '#lib/testing/api.ts';
import { cond, definition, fieldCondition, ID } from '#lib/testing/rules.ts';
import { keyAt, saveErrors } from './errors.ts';
import {
	dateToApi,
	fromApi,
	newAction,
	newCondition,
	newDate,
	newGroup,
	newModel,
	type ConditionNode,
	type GroupNode
} from './model.ts';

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
		expect(saveErrors(refusal(422, { detail }), model)).toEqual({
			byKey: { [group.items[0].key]: "Input should be 'is'" },
			general: null
		});
		// A message with "; " in it stays whole.
		const unknown = refusal(422, {
			detail: 'actions[0]: unknown value x; templates know contact; and more'
		});
		expect(saveErrors(unknown, model).byKey).toEqual({
			[model.actions[0].key]: 'unknown value x; templates know contact; and more'
		});
	});

	it('puts the errors of the trigger date at it', () => {
		const dated = newModel();
		dated.triggers = ['date'];
		dated.date = { ...newDate(), base: 'field', fieldId: ID(105) };
		const wrong = refusal(422, { detail: "date: field 'Notiz' (text) holds no date" });
		expect(saveErrors(wrong, dated)).toEqual({
			byKey: { date: "field 'Notiz' (text) holds no date" },
			general: null,
			dateFault: 'field'
		});
		const gone = missing('field', ID(105));
		expect(saveErrors(gone, dated).byKey).toEqual({ date: m.rule_error_missing() });
		expect(saveErrors(gone, dated).dateFault).toBe('field');
		// The date kept while the rule runs on arrival only is not sent, and not at fault.
		dated.triggers = ['ingest'];
		expect(saveErrors(gone, dated).byKey).toEqual({});
	});

	it('says whether the error of the trigger date is about the shift or the date chosen', () => {
		const dated = newModel();
		dated.triggers = ['date'];
		dated.date = { ...newDate(), base: 'field', fieldId: ID(105) };
		const fault = (detail: string) => saveErrors(refusal(422, { detail }), dated).dateFault;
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
		const placed = refusal(422, {
			detail: 'unknown value x',
			code: 'template_unknown_value',
			params: { at: 'date.shift.count' }
		});
		expect(saveErrors(placed, dated).dateFault).toBe('shift');
		// Nothing at the date: nothing to say.
		expect(saveErrors(refusal(422, { detail: 'name: too long' }), dated).dateFault).toBeUndefined();
	});

	it('puts a message next to the block its place names, and in general without one', () => {
		const invalid = refusal(422, {
			detail: "conditions.all[1].any[1]: operator 'contains' does not apply"
		});
		expect(saveErrors(invalid, model)).toEqual({
			byKey: { [group.items[1].key]: "operator 'contains' does not apply" },
			general: null
		});
		expect(saveErrors(refusal(409, { detail: 'changed meanwhile' }), model)).toEqual({
			byKey: {},
			general: 'changed meanwhile'
		});
	});

	it('keeps the first of two errors at a block, and says all that stand at none', () => {
		const detail = 'name: too long; scope: no space; name: no text; conditions.all[7]: gone';
		expect(saveErrors(refusal(422, { detail }), model)).toEqual({
			byKey: { name: 'too long' },
			general: 'scope: no space; conditions.all[7]: gone'
		});
	});

	it('marks every block that names what is gone, by its reason and not by its words', () => {
		const gone = refusal(404, {
			detail: 'worded otherwise',
			code: 'not_found',
			params: { kind: 'tag', id: ID(4) }
		});
		expect(saveErrors(gone, model).byKey).toEqual({
			[group.items[0].key]: m.rule_error_missing(),
			[model.actions[0].key]: m.rule_error_missing()
		});
	});

	const inOnDay = { ...newDate(), base: 'field' as const, fieldId: ID(105) };
	it.each([
		['a contact', newAction('set_contact', { contact_id: ID(1) }), 'contact', 1],
		['a field', newAction('set_field', { field_id: ID(101), value: 'x' }), 'field', 101],
		[
			'a document type',
			newAction('set_document_type', { document_type_id: ID(9) }),
			'document type',
			9
		],
		['a person', newAction('notify', { recipients: 'users', user_ids: [ID(20)] }), 'user', 20],
		[
			'the field of a day',
			newAction('set_resubmission', { date: dateToApi(inOnDay) }),
			'field',
			105
		]
	] as const)('puts %s that is gone at its action', (_, action, kind, id) => {
		const acting = newModel();
		acting.actions = [action];
		expect(saveErrors(missing(kind, ID(id)), acting).byKey).toEqual({
			[action.key]: m.rule_error_missing()
		});
	});

	it('puts no person who is gone at a notification to the editors, who hides them, and says so', () => {
		const action = newAction('notify', { recipients: 'editors', user_ids: [ID(20)] });
		const told = newModel();
		told.actions = [action];
		const gone = missing('user', ID(20));
		expect(saveErrors(gone, told)).toEqual({ byKey: {}, general: describeError(gone) });
	});

	it('puts a space one may not write to at its action, another refusal in general', () => {
		const forbidden = refusal(403, {
			detail: "no write access to space 'Office'",
			code: 'no_write_access_to_space',
			params: { space: 'Office' },
			space_id: ID(8)
		});
		const said = `${m.error_forbidden()} ${m.reason_no_write_access_to_space({ space: 'Office' })}`;
		expect(saveErrors(forbidden, model).byKey).toEqual({ [model.actions[1].key]: said });
		// A rule that files nowhere has no block for it.
		expect(saveErrors(forbidden, newModel())).toEqual({ byKey: {}, general: said });
		const elsewhere = refusal(403, {
			detail: 'only admins change global rules',
			code: 'admins_only',
			params: { action: 'change_global_rules' }
		});
		expect(saveErrors(elsewhere, model)).toEqual({
			byKey: {},
			general: `${m.error_forbidden()} ${m.reason_admins_only({ action: m.action_change_global_rules() })}`
		});
	});

	it('says a person refused is deactivated where the master data know them so, else gone', () => {
		const notified = fromApi(
			definition({ all: [cond('channel', 'is', 'web')], not: false }, [
				{ type: 'notify', recipients: 'users', user_ids: [ID(20)], title: 'T', text: '' }
			])
		);
		const key = notified.actions[0].key;
		const person = missing('user', ID(20));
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
		const tag = missing('tag', ID(20));
		expect(
			saveErrors(tag, notified, { users: [user({ active: false })], spaces: [] }).byKey
		).toEqual({ [key]: m.rule_error_missing() });
	});

	it("says an invalid pattern in the user's language, at the conditions that hold it", () => {
		// The API names no place, but its reason with a code.
		const refused = (code: ReasonCode, params: Record<string, unknown>, detail: string) =>
			refusal(422, { detail, code, params });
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
		const large = refused(
			'pattern_too_large',
			{ pattern: 'b+', max: 100 },
			"the pattern 'b+' is too large"
		);
		expect(saveErrors(large, patterned)).toEqual({
			byKey: { [inner.items[1].key]: m.reason_pattern_too_large({ pattern: 'b+', max: '100' }) },
			general: null
		});
		// A pattern no condition holds (changed meanwhile), and any other reason without a
		// place: said in general, in the user's language all the same.
		expect(saveErrors(invalid, model)).toEqual({ byKey: {}, general: message });
	});

	it('puts an invalid pattern in a condition step at its condition', () => {
		const condition: ConditionNode = { ...newCondition('text'), op: 'matches', value: '(a' };
		const step = newAction('condition', { conditions: newGroup('all', [condition]) });
		const stepped = newModel();
		stepped.actions = [step, newAction('hide')];
		const invalid = refusal(422, {
			detail: "invalid pattern '(a': missing ) at position 2",
			code: 'pattern_invalid',
			params: { pattern: '(a', detail: 'missing ) at position 2' }
		});
		const message = m.reason_pattern_invalid({ pattern: '(a', detail: 'missing ) at position 2' });
		expect(saveErrors(invalid, stepped)).toEqual({
			byKey: { [condition.key]: message },
			general: null
		});
	});

	describe('in a condition step', () => {
		const first = newCondition('text');
		const inner = newCondition('text');
		const tree = newGroup('all', [first, newGroup('any', [inner])]);
		const step = newAction('condition', { conditions: tree });
		const stepped = newModel();
		stepped.actions = [newAction('hide'), step];
		const placed = (detail: string) => saveErrors(refusal(422, { detail }), stepped);

		it.each([
			['actions[1].conditions.all[0]', first.key],
			['actions[1].conditions.all[1].any[0]', inner.key],
			[
				'actions.1.condition.conditions.AllGroup[ConditionSchema].all.0.ConditionSchema.op',
				first.key
			],
			['actions[1].conditions', tree.key],
			// None of the step's conditions, or no conditions at all: its action.
			['actions[1].conditions.all[7]', step.key],
			['actions[1]', step.key],
			['actions[0].conditions.all[0]', stepped.actions[0].key]
		])('finds the block at %s', (path, key) => {
			expect(keyAt(path, stepped)).toBe(key);
		});

		it('stand at the condition they name, however the API joins its place', () => {
			// Reading the rule names the step, then the place in it; checking its fields both at once.
			const said = { byKey: { [inner.key]: "'DE00' is not a valid IBAN" }, general: null };
			expect(placed("actions[1]: conditions.all[1].any[0]: 'DE00' is not a valid IBAN")).toEqual(
				said
			);
			expect(placed("actions[1].conditions.all[1].any[0]: 'DE00' is not a valid IBAN")).toEqual(
				said
			);
			expect(placed('actions[1]: no step before it is named asked')).toEqual({
				byKey: { [step.key]: 'no step before it is named asked' },
				general: null
			});
		});

		it('are those of its kinds of blocks alone', () => {
			const at = 'actions.1.condition.conditions.AllGroup[ConditionSchema].all';
			expect(
				placed(
					[
						`${at}.0.AllGroup[ConditionSchema].all: Field required`,
						`${at}.0.ConditionSchema.op: Input should be 'is'`,
						`${at}.1.ConditionSchema.field: Field required`,
						'actions.1.condition.conditions.AnyGroup[ConditionSchema].any: Field required'
					].join('; ')
				)
			).toEqual({ byKey: { [first.key]: "Input should be 'is'" }, general: null });
		});
	});

	it("says a value templates do not know in the user's language, at its action", () => {
		// The API's own message has a code and names its place.
		const params = { at: 'actions[0]', value: 'contct', known: ['contact', 'title'] };
		const detail = "actions[0]: unknown value contct; templates know 'contact', 'title'";
		const refused = refusal(422, { detail, code: 'template_unknown_value_at', params });
		const said = saveErrors(refused, model);
		expect(said.general).toBeNull();
		expect(Object.keys(said.byKey)).toEqual([model.actions[0].key]);
		const message = said.byKey[model.actions[0].key];
		expect(message).toContain('contct');
		expect(message).not.toContain('unknown value');
		expect(message).toContain('field.<key>');
		// At a place this rule has nothing at, it is said all the same.
		const elsewhere = saveErrors(
			refusal(422, {
				detail,
				code: 'template_unknown_value_at',
				params: { ...params, at: 'actions[7]' }
			}),
			model
		);
		expect(elsewhere.byKey).toEqual({});
		expect(elsewhere.general).toBe(message);
	});
});
