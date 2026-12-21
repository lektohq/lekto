/**
 * The folder rules as a kind of intake channel (`#lib/rule-channel.ts`): below
 * `rules/folder/`, `/api/v1/folder-rules`, a rule per intake folder.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import FolderRuleForm from '#lib/components/rules/FolderRuleForm.svelte';
import { loadFolderRuleLookup, namesOf, type FolderRuleLookup } from '#lib/folder-rule-lookup.ts';
import {
	actionTexts,
	conditionText,
	createBody,
	folderRulePlaces,
	formOf,
	patchBody,
	treeOf,
	validate,
	type FolderConditionNode,
	type FolderRule,
	type FolderRuleForm as Form
} from '#lib/folder-rules.ts';
import type { IntakeFolder } from '#lib/intake-folders.ts';
import { m } from '#lib/paraglide/messages.js';
import type { RuleChannel } from '#lib/rule-channel.ts';

export const FOLDER_RULES: RuleChannel<
	FolderRule,
	Form,
	FolderRuleLookup,
	FolderConditionNode,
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
	texts: {
		generic: m.folder_rule_generic,
		newTitle: m.folder_rule_new_title,
		notFound: m.folder_rule_not_found,
		place: m.folder_rule_folder,
		every: m.folder_rule_every_hint
	}
};
