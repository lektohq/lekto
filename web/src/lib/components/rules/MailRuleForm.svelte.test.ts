import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { DocumentType, Space, UserName } from '#lib/masterdata.svelte.ts';
import { formOf, newCondition } from '#lib/mail-rules.ts';
import type { Mailbox } from '#lib/mailboxes.ts';
import { MAIL_TEXT_MAX } from '#lib/mail-traits.ts';
import { m } from '#lib/paraglide/messages.js';
import { choose } from '#lib/testing/select.ts';
import MailRuleForm from './MailRuleForm.svelte';

const mailboxes = [
	{ id: 'm1', name: 'Household', folders: ['INBOX'], status: { keywords: [] } }
] as unknown as Mailbox[];
const users = [{ id: 'u1', username: 'erika', display_name: 'Erika', active: true }] as UserName[];
const spaces = [
	{ id: 's1', name: 'Haushalt', personal_of: null, members: [{ user_id: 'u1', role: 'edit' }] },
	{ id: 's2', name: 'Fremd', personal_of: null, members: [] }
] as unknown as Space[];
const types = [{ id: 't1', name: 'E-Mail' }] as DocumentType[];

/** The form of a new mail rule, held in `$state` as the page holds it. */
function show(errors: Record<string, string> = {}, given = formOf(null, 'm1', '')) {
	const form = $state(given);
	render(MailRuleForm, {
		form,
		mailboxes,
		users,
		spaces,
		types,
		errors,
		cancelHref: '/rules',
		onsubmit: vi.fn()
	});
	return form;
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

	it('takes in the text of a condition as much as the check accepts', () => {
		show();
		const value = screen.getByLabelText(m.rule_condition_value());
		expect(value.getAttribute('maxlength')).toBe(String(MAIL_TEXT_MAX));
	});
});
