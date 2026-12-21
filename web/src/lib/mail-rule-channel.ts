/**
 * The mail rules as a kind of intake channel (`#lib/rule-channel.ts`): below `rules/mail/`,
 * `/api/v1/mail-rules`, a rule per mailbox.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import MailRuleForm from '#lib/components/rules/MailRuleForm.svelte';
import { loadMailRuleLookup, namesOf, type MailRuleLookup } from '#lib/mail-rule-lookup.ts';
import {
	actionTexts,
	conditionText,
	createBody,
	formOf,
	mailRulePlaces,
	patchBody,
	treeOf,
	validate,
	type MailConditionNode,
	type MailRule,
	type MailRuleForm as Form
} from '#lib/mail-rules.ts';
import type { Mailbox } from '#lib/mailboxes.ts';
import type { DocumentType } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import type { RuleChannel } from '#lib/rule-channel.ts';

export const MAIL_RULES: RuleChannel<
	MailRule,
	Form,
	MailRuleLookup,
	MailConditionNode,
	{ mailboxes: Mailbox[]; types: DocumentType[] }
> = {
	kind: 'mail',
	query: 'mailbox',
	lookup: loadMailRuleLookup,
	get: (id) => unwrap(api.GET('/api/v1/mail-rules/{id}', { params: { path: { id } } })),
	create: (form, enabled) =>
		unwrap(api.POST('/api/v1/mail-rules', { body: { ...createBody(form), enabled } })),
	change: (id, form, enabled) =>
		unwrap(
			api.PATCH('/api/v1/mail-rules/{id}', {
				params: { path: { id } },
				body: { ...patchBody(form), enabled }
			})
		),
	// A new rule's mailbox proposes its type of the mail text.
	formOf: (rule, lookup, wanted) => {
		const mailbox = lookup.mailboxes.find((entry) => entry.id === wanted) ?? lookup.mailboxes[0];
		return formOf(rule, mailbox?.id ?? '', mailbox?.body_type_id ?? '');
	},
	validate,
	places: mailRulePlaces,
	Form: MailRuleForm,
	formProps: (lookup) => ({ mailboxes: lookup.mailboxes, types: lookup.types }),
	placeOf: (rule, lookup) => lookup.mailboxes.find((entry) => entry.id === rule.mailbox_id)?.name,
	treeOf,
	conditionText,
	actionTexts: (rule, lookup) => actionTexts(rule, namesOf(lookup)),
	texts: {
		generic: m.mail_rule_generic,
		newTitle: m.mail_rule_new_title,
		notFound: m.mail_rule_not_found,
		place: m.mail_rule_mailbox,
		every: m.mail_rule_every_hint
	}
};
