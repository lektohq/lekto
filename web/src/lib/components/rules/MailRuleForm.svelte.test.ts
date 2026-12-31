import { fireEvent, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { formOf, newCondition, STEP_LABELS } from '#lib/mail-rules.ts';
import type { Mailbox } from '#lib/mailboxes.ts';
import { MAIL_TEXT_MAX } from '#lib/mail-traits.ts';
import { m } from '#lib/paraglide/messages.js';
import { userOf, intakeSpaceOf, documentTypeOf } from '#lib/testing/master-data.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import { isOff } from '#lib/testing/greyed.ts';
import MailRuleForm from './MailRuleForm.svelte';

const mailboxes = [
	{ id: 'm1', name: 'Household', folders: ['INBOX'], status: { keywords: [] } },
	{ id: 'm2', name: 'Office', folders: ['Archiv'], status: { keywords: [] } }
] as unknown as Mailbox[];
const users = [userOf({ id: 'u1', username: 'erika', display_name: 'Erika' })];
const spaces = [
	intakeSpaceOf({ id: 's1', name: 'Haushalt', editors: ['u1'] }),
	intakeSpaceOf({ id: 's2', name: 'Fremd' })
];
const types = [documentTypeOf({ id: 't1', name: 'E-Mail' })];

/** The form of a new mail rule, held in `$state` as the page holds it. */
function show(errors: Record<string, string> = {}, given = formOf(null, 'm1', ''), busy = false) {
	const form = $state(given);
	const onsubmit = vi.fn();
	render(MailRuleForm, {
		form,
		mailboxes,
		users,
		spaces,
		types,
		stored: false,
		errors,
		cancelHref: '/rules',
		busy,
		onsubmit
	});
	return Object.assign(form, { onsubmit });
}

describe('the editor of a mail rule', () => {
	it('shows what is wrong under the block it belongs to', () => {
		const form = show({ name: 'no name', user: 'no person' });
		// The name's error is the field's description; the person's stands in the person's row.
		const name = screen.getByLabelText(m.field_name());
		expect(name.getAttribute('aria-invalid')).toBe('true');
		const described = name.getAttribute('aria-describedby')!;
		expect(document.getElementById(described)?.textContent).toBe('no name');
		const row = screen.getByText('no person').closest('[data-rule-row]')!;
		expect(row.querySelector('#mail-rule-user')).not.toBeNull();
		expect(form.conditions.items).toHaveLength(1);
	});

	it('says what is wrong with the mailbox of the rule', () => {
		show({ mailbox: 'gone meanwhile' });
		expect(screen.getByText('gone meanwhile')).toBeTruthy();
	});

	it.each([
		['once', false, 1],
		['not again while it is being saved', true, 0]
	])('is sent %s', async (_what, busy, times) => {
		const form = show({}, formOf(null, 'm1', ''), busy);
		await fireEvent.submit(screen.getByLabelText(m.field_name()).closest('form')!);
		expect(form.onsubmit).toHaveBeenCalledTimes(times);
	});

	it('keeps "Speichern und Probelauf" to be pressed, so that the problems get named', () => {
		show();
		const button = screen.getByRole('button', { name: m.rule_save() });
		expect(button.hasAttribute('disabled')).toBe(false);
	});

	it('names a space the person does not edit and says saving needs another', () => {
		const form = formOf(null, 'm1', '');
		form.userId = 'u1';
		form.spaceId = 's2';
		form.shown = ['space'];
		show({}, form);
		expect(screen.getByText(m.rule_space_unreachable_hint())).toBeTruthy();
	});

	it.each([
		['folder', 'subject', 'INBOX'],
		['importance', 'sender', 'high']
	] as const)('empties the value of a condition moved from %s to %s', async (from, to, value) => {
		const given = formOf(null, 'm1', '');
		const condition = newCondition(from);
		condition.value = value;
		given.conditions.items = [condition];
		const form = show({}, given);
		await choose(userEvent.setup(), screen.getByLabelText(m.rule_condition_subject()), to);
		expect(form.conditions.items[0]).toMatchObject({ field: to, value: '' });
	});

	it('says that the rule applies to every mail once it has no condition, not before', async () => {
		show();
		expect(screen.queryByText(m.mail_rule_every_hint())).toBeNull();
		await userEvent.click(
			screen.getByRole('button', {
				name: m.rule_remove_of({ name: m.rule_row_condition({ number: 1 }) })
			})
		);
		expect(screen.getByText(m.mail_rule_every_hint())).toBeTruthy();
	});

	it('takes in the text of a condition as much as the check accepts', () => {
		show();
		const value = screen.getByLabelText(m.rule_condition_value());
		expect(value.getAttribute('maxlength')).toBe(String(MAIL_TEXT_MAX));
	});
});

describe('the actions of a mail rule', () => {
	const steps = () => formOf(null, 'm1', '');
	const step = (action: 'flag' | 'read' | 'unread' | 'move' | 'trash', value = '') => ({
		key: action,
		action,
		value
	});
	/** A button of the row of the step named so. */
	const inStep = (label: string, name: string) =>
		within(screen.getByText(label).closest<HTMLElement>('[data-rule-row]')!).getByRole('button', {
			name
		});

	it('offers no person once nothing is taken from the mail', () => {
		const given = steps();
		given.parts = 'nothing';
		show({}, given);
		expect(document.querySelector('#mail-rule-user')).toBeNull();
	});

	it('moves no step below the one that ends the list, removes and changes the one chosen', async () => {
		const given = steps();
		given.steps = [step('read'), step('flag', 'red'), step('trash')];
		const form = show({}, given);
		expect(isOff(inStep(STEP_LABELS.read(), m.rule_move_down()))).toBe(false);
		expect(isOff(inStep(STEP_LABELS.flag(), m.rule_move_down()))).toBe(true);
		const flag = screen.getByLabelText(STEP_LABELS.flag());
		const other = (await optionsOf(flag))
			.map((option) => option.value)
			.find((v) => v && v !== 'red')!;
		await choose(userEvent.setup(), flag, other);
		expect(form.steps[1].value).toBe(other);
		await userEvent.click(inStep(STEP_LABELS.flag(), m.rule_remove()));
		expect(form.steps.map((item) => item.action)).toEqual(['read', 'trash']);
	});

	it('says what is wrong with a step at that step', () => {
		const given = steps();
		given.steps = [
			{ ...step('flag', 'red'), key: 's1' },
			{ ...step('move'), key: 's2' }
		];
		show({ s2: 'no folder' }, given);
		const row = screen.getByText('no folder').closest<HTMLElement>('[data-rule-row]')!;
		expect(within(row).getByLabelText(m.mail_rule_move_to()).getAttribute('aria-invalid')).toBe(
			'true'
		);
	});

	it('offers the folders of the mailbox of the rule', async () => {
		const condition = newCondition('folder');
		const given = formOf(null, 'm2', '');
		given.conditions.items = [condition];
		show({}, given);
		const names = (await optionsOf(screen.getByLabelText(m.rule_condition_value()))).map(
			(option) => option.value
		);
		expect(names).toContain('Archiv');
		expect(names).not.toContain('INBOX');
	});
});
