import { fireEvent, render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { tick, type ComponentProps } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { FILTER_CONDITION_FIELDS } from '#lib/filter-tree.ts';
import type { Tag } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { changeOperator, newCondition, type Operator } from '#lib/rules/model.ts';
import ConditionRow from './ConditionRow.svelte';
import { fieldOf, lookupOf, tagOf } from '#lib/testing/master-data.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	fields: [],
	spaces: [],
	users: []
});

afterEach(() => {
	phone.override(null);
	session.clear();
});

describe('a condition on the mail', () => {
	it('names "Mail" as its subject and the part of the mail in a second choice', () => {
		const condition = $state({ ...newCondition('mail_cc'), value: 'john@example.test' });
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		expect(screen.getByLabelText(m.rule_condition_subject()).textContent).toContain(
			m.rule_field_mail()
		);
		expect(screen.getByLabelText(m.rule_condition_mail_part()).textContent).toContain(
			m.mail_rule_field_cc()
		);
	});

	it('has no second choice for other subjects', () => {
		const condition = $state(newCondition('contact'));
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		expect(screen.queryByLabelText(m.rule_condition_mail_part())).toBeNull();
	});
});

describe('a condition on the intake folder', () => {
	it('names "Ordner" as its subject and the part in a second choice, the folder for admins', async () => {
		const condition = $state({ ...newCondition('folder_filename'), value: 'scan' });
		const { rerender } = render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		expect(screen.getByLabelText(m.rule_condition_subject()).textContent).toContain(
			m.rule_field_folder()
		);
		const part = screen.getByLabelText(m.rule_condition_folder_part());
		expect(part.textContent).toContain(m.folder_rule_field_filename());
		const parts = async () => (await optionsOf(part)).map(({ value }) => value);
		// Nobody loaded the folders: the folder itself is no choice.
		expect(await parts()).toEqual(['folder_subfolder', 'folder_filename']);
		await rerender({ lookup: { ...lookup, folders: [{ id: 'scanner', name: 'Scanner' }] } });
		expect(await parts()).toContain('folder');
	});

	it('explains a pattern of paths and heeds no case there', () => {
		const condition = $state({ ...newCondition('folder_subfolder'), value: '**/post' });
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		expect(condition.op).toBe('matches');
		expect(screen.getByLabelText(m.hint_about({ name: m.rule_path_pattern() }))).toBeTruthy();
		expect(screen.queryByText(m.rule_case_sensitive())).toBeNull();
	});
});

describe('a condition whose subject has parts', () => {
	it.each([
		['mail', m.rule_field_mail, 'mail_sender'],
		['folder', m.rule_field_folder, 'folder_subfolder']
	] as const)('starts at the %s with a part everybody may choose', async (_, subject, first) => {
		const condition = $state(newCondition('contact'));
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		await choose(userEvent, screen.getByLabelText(m.rule_condition_subject()), subject());
		expect(condition.field).toBe(first);
	});
});

describe('a condition on a date', () => {
	it.each([
		['the document date', { ...newCondition('document_date') }, '2026-11-01'],
		['the resubmission', { ...newCondition('resubmission') }, '2026-11-02'],
		['the retention date', { ...newCondition('retention') }, '2026-11-03'],
		['a step after a date', { ...newCondition('step'), path: 'answer.due' }, '2026-12-24']
	])('compares %s in the date field of the UI, not of the browser', async (_, base, typed) => {
		const condition = $state({ ...base, op: 'gt' as const, value: '2026-10-26' });
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		const field = screen.getByLabelText(m.rule_condition_value()) as HTMLInputElement;
		expect(field.dataset.stand).toBe('DateInput');
		expect(field.value).toBe('2026-10-26');
		await fireEvent.input(field, { target: { value: typed } });
		expect(condition.value).toBe(typed);
	});

	it('keeps a number of a step as it is typed, and none where the field is empty', async () => {
		const condition = $state({
			...newCondition('step'),
			path: 'answer.total',
			op: 'is' as const,
			value: '12.50' as string | boolean
		});
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		const field = screen.getByLabelText(m.rule_condition_value()) as HTMLInputElement;
		expect([field.type, field.value]).toEqual(['number', '12.50']);
		// Emptied: it stays empty and is no 0, which nobody typed.
		await fireEvent.input(field, { target: { value: '' } });
		expect([field.type, field.value]).toEqual(['number', '']);
		expect(condition.value).toBe('');
		await fireEvent.input(field, { target: { value: '-5' } });
		expect(condition.value).toBe('-5');
		await fireEvent.input(field, { target: { value: '.5' } });
		expect([field.value, condition.value]).toEqual(['.5', '0.5']);
	});

	it('shows no number typed before once the value is gone', async () => {
		const condition = $state({
			...newCondition('step'),
			path: 'answer.total',
			op: 'is' as Operator,
			value: '1' as string | null
		});
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		await fireEvent.input(screen.getByLabelText(m.rule_condition_value()), {
			target: { value: '12' }
		});
		changeOperator(condition, 'present', []);
		await tick();
		changeOperator(condition, 'is', []);
		await tick();
		const field = screen.getByLabelText(m.rule_condition_value()) as HTMLInputElement;
		expect([field.value, condition.value]).toEqual(['', '']);
	});

	it('keeps a text of digits a text while it is typed', async () => {
		const condition = $state({
			...newCondition('step'),
			path: 'answer.code',
			op: 'is' as const,
			value: '' as string | boolean
		});
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		const field = screen.getByLabelText(m.rule_condition_value()) as HTMLInputElement;
		await fireEvent.input(field, { target: { value: '007' } });
		expect([field.type, field.value, condition.value]).toEqual(['text', '007', '007']);
	});

	it.each([
		['a number', '12', () => m.rule_value_text()],
		['a text', 'open', () => m.rule_value_number()],
		['yes', true, () => m.rule_value_text()]
	])('empties %s of a step where another kind of value is chosen', async (_, value, kind) => {
		const condition = $state({
			...newCondition('step'),
			path: 'answer.total',
			op: 'is' as const,
			value: value as string | boolean
		});
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		await choose(userEvent, screen.getByLabelText(m.rule_value_kind()), kind());
		expect(condition.value).toBe('');
	});
});

describe('a condition on the state hidden', () => {
	it('asks yes or no', async () => {
		const condition = $state(newCondition('hidden'));
		render(ConditionRow, { condition, lookup, onremove: vi.fn() });
		expect(condition.value).toBe(true);
		await choose(userEvent.setup(), screen.getByLabelText(m.rule_condition_value()), m.value_no());
		expect(condition.value).toBe(false);
	});
});

describe('a condition on tags, groups or the topic', () => {
	const tag = (id: string, name: string, scope: Tag['scope']) => tagOf({ id, name, scope });
	const tagged = lookupOf({
		...lookup,
		tags: [
			tag('t1', 'Steuer', 'document'),
			tag('t2', 'Miete', 'document'),
			tag('o1', 'Wohnen', 'topic')
		]
	});

	it.each([
		['tags', 'contains', 't1', 'Steuer'],
		['topic', 'is', 'o1', 'Wohnen']
	] as const)(
		'chooses the one of %s in the tag picker, not in a select',
		(field, op, value, name) => {
			const condition = $state({ ...newCondition(field), op, value });
			render(ConditionRow, { condition, lookup: tagged, onremove: vi.fn() });
			// The chosen one stands as its chip in the picker's group; no combobox lists the tags.
			const picker = screen.getByRole('group', { name: m.rule_condition_value() });
			expect(picker.textContent).toContain(name);
			expect(screen.queryByRole('combobox', { name: m.rule_condition_value() })).toBeNull();
		}
	);

	it('chooses several for "is one of" in the tag picker too', () => {
		const condition = $state({ ...newCondition('tags'), op: 'in' as const, value: ['t1', 't2'] });
		render(ConditionRow, { condition, lookup: tagged, onremove: vi.fn() });
		const picker = screen.getByRole('group', { name: m.rule_condition_value() });
		expect(picker.textContent).toContain('Steuer');
		expect(picker.textContent).toContain('Miete');
	});
});

describe('a condition of the filters', () => {
	const filterProps = {
		lookup,
		subjects: FILTER_CONDITION_FIELDS,
		lenses: [{ id: 'l1', name: 'Erledigt' }],
		onremove: vi.fn()
	};

	it('offers what no row has, a lens too, and no pattern', async () => {
		const condition = $state(newCondition('folder_subfolder'));
		render(ConditionRow, { condition, ...filterProps });
		const subjects = await optionsOf(screen.getByLabelText(m.rule_condition_subject()));
		const values = subjects.map((option) => option.value);
		expect(values).toContain('lens');
		expect(values).toContain('resubmission');
		expect(values).toContain('retention');
		expect(values).not.toContain('contact');
		expect(values).not.toContain('text');
		// The document date has the period, the state hidden the row "Status".
		expect(values).not.toContain('document_date');
		expect(values).not.toContain('hidden');
		const operators = await optionsOf(screen.getByLabelText(m.rule_condition_operator()));
		expect(operators.map((option) => option.value)).not.toContain('matches');
	});

	it('names a lens and whether a document is in it', async () => {
		const user = userEvent.setup();
		const condition = $state(newCondition('field'));
		render(ConditionRow, { condition, ...filterProps });
		await choose(user, screen.getByLabelText(m.rule_condition_subject()), 'lens');
		expect(condition).toMatchObject({ field: 'lens', op: 'is', value: '' });
		const operators = await optionsOf(screen.getByLabelText(m.rule_condition_operator()));
		expect(operators.map((option) => option.label)).toEqual([
			m.filter_lens_is(),
			m.filter_lens_is_not()
		]);
		await choose(user, screen.getByLabelText(m.rule_condition_value()), 'Erledigt');
		expect(condition.value).toBe('l1');
	});
});

describe('a condition on a field of the documents', () => {
	it.each([
		['amount', 'is', m.rule_op_number_is],
		['date', 'gt', m.rule_op_date_gt],
		['period', 'gt', m.rule_op_period_gt]
	] as const)(
		'names its comparisons in the words of its type: %s',
		async (data_type, op, named) => {
			const condition = $state({ ...newCondition('field'), fieldId: 'f1' });
			const fields = [fieldOf({ id: 'f1', data_type })];
			render(ConditionRow, { condition, lookup: lookupOf({ fields }), onremove: vi.fn() });
			const operators = await optionsOf(screen.getByLabelText(m.rule_condition_operator()));
			expect(operators).toContainEqual({ value: op, label: named() });
		}
	);
});

describe('a condition on a mailbox that is not there any more', () => {
	it('keeps it, and says that it is unknown', () => {
		const condition = $state({ ...newCondition('mail_mailbox'), value: 'm9' });
		const mailboxes = [{ id: 'm1', name: 'Haushalt', keywords: [] }];
		render(ConditionRow, { condition, lookup: { ...lookup, mailboxes }, onremove: vi.fn() });
		expect(screen.getByLabelText(m.rule_condition_value()).textContent).toContain(m.rule_unknown());
		expect(condition.value).toBe('m9');
	});
});

describe('what a condition holds after one change', () => {
	const tags = lookupOf({
		...lookup,
		tags: [tagOf({ id: 't1', name: 'Steuer' }), tagOf({ id: 't2', name: 'Miete' })],
		contacts: [
			{ id: 'c1', name: 'Stadtwerke', aliases: [] },
			{ id: 'c2', name: 'Versorger', aliases: [] }
		]
	});

	/** The row of `given`, held in `$state` as a page holds it. */
	function row(
		given: ReturnType<typeof newCondition>,
		more: Partial<ComponentProps<typeof ConditionRow>> = {}
	) {
		const condition = $state(given);
		render(ConditionRow, { condition, lookup: tags, onremove: vi.fn(), ...more });
		return condition;
	}

	const value = () => screen.getByLabelText(m.rule_condition_value()) as HTMLInputElement;
	const values = () => screen.getAllByLabelText(m.rule_condition_value()) as HTMLInputElement[];

	it('keeps the part of the mail when "Mail" is chosen again', async () => {
		phone.override(true);
		const condition = row({ ...newCondition('mail_cc'), value: 'john@example.test' });
		await choose(userEvent, screen.getByLabelText(m.rule_condition_subject()), m.rule_field_mail());
		expect(condition).toMatchObject({ field: 'mail_cc', value: 'john@example.test' });
	});

	it('takes no pattern as the first comparison of a filter', async () => {
		const condition = row(newCondition('contact'), {
			subjects: FILTER_CONDITION_FIELDS,
			lenses: []
		});
		await choose(
			userEvent,
			screen.getByLabelText(m.rule_condition_subject()),
			m.rule_field_folder()
		);
		expect(condition.field).toBe('folder_subfolder');
		expect(condition.op).not.toBe('matches');
	});

	it('compares what a step brought after or before with a number or a date', async () => {
		row({ ...newCondition('step'), path: 'answer.due', op: 'gt', value: '' });
		const kinds = await optionsOf(screen.getByLabelText(m.rule_value_kind()));
		expect(kinds.map((kind) => kind.value)).toEqual(['number', 'date']);
	});

	it('takes the path of a step without the blanks around it', async () => {
		const condition = row(newCondition('step'));
		await fireEvent.input(screen.getByLabelText(m.rule_step_path()), {
			target: { value: ' answer.due ' }
		});
		expect(condition.path).toBe('answer.due');
	});

	it('looks for the kind of fact chosen', async () => {
		const condition = row(newCondition('fact'));
		const kind = screen.getByLabelText(m.facts_add_kind());
		const other = (await optionsOf(kind)).find(
			(option) => option.value !== 'invoice_number' && option.value !== ''
		)!.value;
		await choose(userEvent, kind, other);
		expect(condition.factKind).toBe(other);
	});

	it('takes the contact chosen instead of the one before', async () => {
		const condition = row({ ...newCondition('contact'), value: 'c1' });
		await choose(userEvent, value(), 'Versorger');
		expect(condition.value).toBe('c2');
	});

	it('empties the date of a condition with its field', async () => {
		const condition = row({ ...newCondition('document_date'), op: 'gt', value: '2026-10-26' });
		await fireEvent.input(value(), { target: { value: '' } });
		expect(condition.value).toBe('');
	});

	it('keeps several tags where one of them is taken off "is one of"', async () => {
		const condition = row({ ...newCondition('tags'), op: 'in', value: ['t1', 't2'] });
		await userEvent.click(
			screen.getByRole('button', { name: m.rule_remove_value({ name: 'Steuer' }) })
		);
		expect(condition.value).toEqual(['t2']);
	});

	it('makes no new tag while choosing one for a condition', async () => {
		signIn('admin');
		row({ ...newCondition('tags'), op: 'contains', value: '' });
		await userEvent.click(screen.getByRole('button', { name: m.field_tag_add() }));
		expect(await screen.findByLabelText(m.assignment_search())).toBeTruthy();
		expect(screen.queryByLabelText(m.picker_search_create())).toBeNull();
	});

	it('chooses every one of several values', async () => {
		const condition = row({ ...newCondition('channel'), op: 'in', value: [] });
		const boxes = screen.getAllByRole('checkbox');
		await userEvent.click(boxes[0]);
		await userEvent.click(boxes[1]);
		expect(condition.value).toHaveLength(2);
	});

	it('changes, removes and adds one of several typed values', async () => {
		const condition = row({ ...newCondition('fact'), op: 'in', value: ['a', 'b', 'a'] });
		await fireEvent.input(values()[1], { target: { value: 'x' } });
		expect(condition.value).toEqual(['a', 'x', 'a']);
		await userEvent.click(
			screen.getAllByRole('button', { name: m.rule_remove_value({ name: 'a' }) })[0]
		);
		expect(condition.value).toEqual(['x', 'a']);
		await userEvent.click(screen.getByRole('button', { name: m.rule_add_value() }));
		expect(condition.value).toEqual(['x', 'a', '']);
	});

	it('heeds the case of a pattern where asked to', async () => {
		const condition = row({ ...newCondition('text'), op: 'matches', value: 'a' });
		await userEvent.click(screen.getByRole('checkbox', { name: m.rule_case_sensitive() }));
		expect(condition.caseSensitive).toBe(true);
	});
});
