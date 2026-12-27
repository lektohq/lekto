import { fireEvent, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { FOLDER_VALUE_MAX, formOf, newCondition } from '#lib/folder-rules.ts';
import type { IntakeFolder } from '#lib/intake-folders.ts';
import { m } from '#lib/paraglide/messages.js';
import { userOf, intakeSpaceOf } from '#lib/testing/master-data.ts';
import { choose } from '#lib/testing/select.ts';
import { folderOf } from '#lib/testing/system.ts';
import FolderRuleForm from './FolderRuleForm.svelte';

const folders: IntakeFolder[] = [folderOf()];
const users = [userOf({ id: 'u1', username: 'erika', display_name: 'Erika' })];
const spaces = [
	intakeSpaceOf({ id: 's1', name: 'Haushalt', editors: ['u1'] }),
	intakeSpaceOf({ id: 's2', name: 'Fremd' })
];

/** The form of a new folder rule, held in `$state` as the page holds it. */
function show(errors: Record<string, string> = {}, given = formOf(null, 'f1'), busy = false) {
	const form = $state(given);
	const onsubmit = vi.fn();
	render(FolderRuleForm, {
		form,
		folders,
		users,
		spaces,
		stored: false,
		errors,
		cancelHref: '/rules',
		busy,
		onsubmit
	});
	return Object.assign(form, { onsubmit });
}

describe('the editor of a folder rule', () => {
	it('shows what is wrong under the block it belongs to', () => {
		const form = show({ name: 'no name', user: 'no person' });
		// The name's error is the field's description; the person's stands in the person's row.
		const name = screen.getByLabelText(m.field_name());
		expect(name.getAttribute('aria-invalid')).toBe('true');
		const described = name.getAttribute('aria-describedby')!;
		expect(document.getElementById(described)?.textContent).toBe('no name');
		const row = screen.getByText('no person').closest('[data-rule-row]')!;
		expect(row.querySelector('#folder-rule-user')).not.toBeNull();
		expect(form.conditions.items).toHaveLength(1);
	});

	it('marks the condition the check refuses', () => {
		const given = formOf(null, 'f1');
		const { key } = given.conditions.items[0] as { key: string };
		show({ [key]: 'not a valid pattern' }, given);
		const value = screen.getByLabelText(m.rule_condition_value());
		expect(value.getAttribute('aria-invalid')).toBe('true');
		expect(screen.getByText('not a valid pattern')).toBeTruthy();
	});

	it('says what is wrong with the folder of the rule', () => {
		show({ folder: 'gone meanwhile' });
		expect(screen.getByText('gone meanwhile')).toBeTruthy();
	});

	it.each([
		['once', false, 1],
		['not again while it is being saved', true, 0]
	])('is sent %s', async (_what, busy, times) => {
		const form = show({}, formOf(null, 'f1'), busy);
		await fireEvent.submit(screen.getByLabelText(m.field_name()).closest('form')!);
		expect(form.onsubmit).toHaveBeenCalledTimes(times);
	});

	it('keeps "Speichern und Probelauf" to be pressed, so that the problems get named', () => {
		show();
		const button = screen.getByRole('button', { name: m.rule_save() });
		expect(button.hasAttribute('disabled')).toBe(false);
	});

	it('names a space the person does not edit and says saving needs another', () => {
		const form = formOf(null, 'f1');
		form.userId = 'u1';
		form.spaceId = 's2';
		form.space = true;
		show({}, form);
		expect(screen.getByText(m.rule_space_unreachable_hint())).toBeTruthy();
	});

	it('empties the value of a condition moved from the type to another field', async () => {
		const given = formOf(null, 'f1');
		const condition = newCondition('file_type');
		condition.value = 'pdf';
		given.conditions.items = [condition];
		const form = show({}, given);
		await choose(userEvent.setup(), screen.getByLabelText(m.rule_condition_subject()), 'filename');
		expect(form.conditions.items[0]).toMatchObject({ field: 'filename', value: '' });
	});

	it('takes in the text of a condition as much as the check accepts', () => {
		show();
		const value = screen.getByLabelText(m.rule_condition_value());
		expect(value.getAttribute('maxlength')).toBe(String(FOLDER_VALUE_MAX));
	});
});

describe('the space of a folder rule', () => {
	it('is forgotten with its action', async () => {
		const given = formOf(null, 'f1');
		given.space = true;
		given.spaceId = 's1';
		const form = show({}, given);
		const row = screen
			.getByLabelText(m.rule_action_set_space())
			.closest<HTMLElement>('[data-rule-row]')!;
		await userEvent.click(within(row).getByRole('button', { name: m.rule_remove() }));
		expect([form.space, form.spaceId]).toEqual([false, '']);
	});
});
