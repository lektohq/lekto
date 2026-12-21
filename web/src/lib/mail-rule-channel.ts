/**
 * The mail rules as a kind of intake channel (`#lib/rule-channel.ts`): below `rules/mail/`,
 * `/api/v1/mail-rules`, a rule per mailbox.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import MailRuleForm from '#lib/components/rules/MailRuleForm.svelte';
import { loadMailRuleLookup, namesOf, type MailRuleLookup } from '#lib/mail-rule-lookup.ts';
import { formatMoment, formatNumber } from '#lib/i18n.ts';
import {
	actionTexts,
	conditionText,
	createBody,
	dryRunBody,
	formOf,
	mailRulePlaces,
	mailsCount,
	patchBody,
	treeOf,
	validate,
	type DryRunMail,
	type MailConditionNode,
	type MailRule,
	type MailRuleForm as Form
} from '#lib/mail-rules.ts';
import { folderLabel, type Mailbox } from '#lib/mailboxes.ts';
import type { DocumentType } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import type { RuleChannel } from '#lib/rule-channel.ts';
import { switchMailRule } from '#lib/rules/switch.ts';

export const MAIL_RULES: RuleChannel<
	MailRule,
	Form,
	MailRuleLookup,
	MailConditionNode,
	DryRunMail,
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
	remove: (id) => unwrap(api.DELETE('/api/v1/mail-rules/{id}', { params: { path: { id } } })),
	switch: switchMailRule,
	dryRun: (rule) => unwrap(api.POST('/api/v1/mail-rules/dry-run', { body: dryRunBody(rule) })),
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
	row: (item) => ({
		title: item.subject || m.mail_rule_no_subject(),
		details: [
			item.sender,
			formatMoment(item.arrived_at),
			folderLabel(item.folder),
			item.attachments.length
				? m.mail_rule_dry_run_attachments({ count: formatNumber(item.attachments.length) })
				: ''
		]
	}),
	texts: {
		generic: m.mail_rule_generic,
		newTitle: m.mail_rule_new_title,
		notFound: m.mail_rule_not_found,
		place: m.mail_rule_mailbox,
		every: m.mail_rule_every_hint,
		badge: (name) => m.mail_rules_mailbox({ name }),
		deleteConfirm: m.mail_rule_delete_confirm,
		savedHint: m.mail_rule_saved_hint,
		applyHint: m.mail_rule_apply_hint,
		dryRunNone: m.mail_rule_dry_run_none,
		dryRun: () => ({
			count: mailsCount,
			share: (taken, total) => m.mail_rule_preview_count({ taken, total: formatNumber(total) }),
			waiting: (count) => m.mail_rule_preview_waiting({ count: formatNumber(count) }),
			next: m.mail_rule_group_waiting(),
			nothing: (count) =>
				count === 1
					? m.mail_rule_preview_nothing_one()
					: m.mail_rule_preview_nothing({ count: formatNumber(count) })
		}),
		// It takes them at the fetch that follows.
		switchedOn: (count) =>
			count === 1
				? m.mail_rule_switched_on_fetch_one()
				: count > 1
					? m.mail_rule_switched_on_fetch({ count: formatNumber(count) })
					: undefined
	}
};
