import { fireEvent, render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { tick } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { FILTER_CONDITION_FIELDS } from '#lib/filter-tree.ts';
import type { Tag } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { changeOperator, newCondition, type Operator } from '#lib/rules/model.ts';
import ConditionRow from './ConditionRow.svelte';
import { lookupOf, tagOf } from '#lib/testing/master-data.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	fields: [],
	spaces: [],
	users: []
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
