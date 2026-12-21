/**
 * The folder rules as a kind of intake channel (`#lib/rule-channel.ts`): below
 * `rules/folder/`, `/api/v1/folder-rules`, a rule per intake folder.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import FolderRuleForm from '#lib/components/rules/FolderRuleForm.svelte';
import { fileTypeLabel } from '#lib/folder-fields.ts';
import { loadFolderRuleLookup, namesOf, type FolderRuleLookup } from '#lib/folder-rule-lookup.ts';
import {
	actionTexts,
	conditionText,
	createBody,
	dryRunBody,
	filesCount,
	folderRulePlaces,
	formOf,
	patchBody,
	treeOf,
	validate,
	type DryRunFile,
	type FolderConditionNode,
	type FolderRule,
	type FolderRuleForm as Form
} from '#lib/folder-rules.ts';
import { formatMoment, formatNumber } from '#lib/i18n.ts';
import type { IntakeFolder } from '#lib/intake-folders.ts';
import { m } from '#lib/paraglide/messages.js';
import type { RuleChannel } from '#lib/rule-channel.ts';
import { switchFolderRule } from '#lib/rules/switch.ts';

export const FOLDER_RULES: RuleChannel<
	FolderRule,
	Form,
	FolderRuleLookup,
	FolderConditionNode,
	DryRunFile,
	{ folders: IntakeFolder[] }
> = {
	kind: 'folder',
	query: 'folder',
	lookup: loadFolderRuleLookup,
	get: (id) => unwrap(api.GET('/api/v1/folder-rules/{id}', { params: { path: { id } } })),
	create: (form, enabled) =>
		unwrap(api.POST('/api/v1/folder-rules', { body: { ...createBody(form), enabled } })),
	change: (id, form, enabled) =>
		unwrap(
			api.PATCH('/api/v1/folder-rules/{id}', {
				params: { path: { id } },
				body: { ...patchBody(form), enabled }
			})
		),
	remove: (id) => unwrap(api.DELETE('/api/v1/folder-rules/{id}', { params: { path: { id } } })),
	switch: switchFolderRule,
	dryRun: (rule) => unwrap(api.POST('/api/v1/folder-rules/dry-run', { body: dryRunBody(rule) })),
	formOf: (rule, lookup, wanted) => {
		const folder = lookup.folders.find((entry) => entry.id === wanted) ?? lookup.folders[0];
		return formOf(rule, folder?.id ?? '');
	},
	validate,
	places: folderRulePlaces,
	Form: FolderRuleForm,
	formProps: (lookup) => ({ folders: lookup.folders }),
	placeOf: (rule, lookup) => lookup.folders.find((entry) => entry.id === rule.folder_id)?.name,
	treeOf,
	conditionText,
	actionTexts: (rule, lookup) => actionTexts(rule, namesOf(lookup)),
	row: (item) => ({
		title: item.filename,
		details: [
			item.subfolder ? `${item.subfolder}/` : '',
			formatMoment(item.read_at),
			item.file_type ? fileTypeLabel(item.file_type) : ''
		]
	}),
	texts: {
		generic: m.folder_rule_generic,
		newTitle: m.folder_rule_new_title,
		notFound: m.folder_rule_not_found,
		place: m.folder_rule_folder,
		every: m.folder_rule_every_hint,
		badge: (name) => m.folder_rules_folder({ name }),
		deleteConfirm: m.folder_rule_delete_confirm,
		savedHint: m.folder_rule_saved_hint,
		applyHint: m.folder_rule_apply_hint,
		dryRunNone: m.folder_rule_dry_run_none,
		dryRun: () => ({
			count: filesCount,
			share: (taken, total) => m.folder_rule_preview_count({ taken, total: formatNumber(total) }),
			waiting: (count) => m.folder_rule_preview_waiting({ count: formatNumber(count) }),
			next: m.folder_rule_group_waiting(),
			nothing: (count) =>
				count === 1
					? m.folder_rule_preview_nothing_one()
					: m.folder_rule_preview_nothing({ count: formatNumber(count) })
		}),
		// It takes them at the run that follows.
		switchedOn: (count) =>
			count === 1
				? m.folder_rule_switched_on_scan_one()
				: count > 1
					? m.folder_rule_switched_on_scan({ count: formatNumber(count) })
					: undefined
	}
};
