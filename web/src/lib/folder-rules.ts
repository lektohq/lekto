/**
 * Folder rules (Regeln › Ordner): what an intake folder's files bring in. The form of the
 * editor as the API takes it, and a rule in one line for the list; as the mail rules
 * (`#lib/mail-rules.ts`), with the conditions on a file and no steps afterwards.
 */
import type { components } from '#lib/api/schema.ts';
import { formatNumber, quoted } from '#lib/i18n.ts';
import type { Space } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	fileTypeLabel,
	FOLDER_FIELD_LABELS,
	FOLDER_FIELD_OPERATORS,
	type FolderField,
	type FolderOperator
} from '#lib/folder-fields.ts';
import { pathOperatorLabel } from '#lib/rules/describe.ts';
import { keyInTree, partsOf, type Places } from '#lib/rules/errors.ts';
import { DEFAULT_PRIORITY, isPathPattern, LIMITS } from '#lib/rules/model.ts';
import {
	conditionsOf,
	emptyGroups,
	levelOf,
	newGroup,
	nextKey,
	treeFromApi,
	treeText,
	treeToApi,
	TREE_LIMITS,
	type ApiTree,
	type TreeGroup
} from '#lib/rules/tree.ts';
import { own } from '#lib/utils.ts';

export type FolderRule = components['schemas']['FolderRuleOut'];
export type FolderRuleCreate = components['schemas']['FolderRuleCreate'];
export type FolderRulePatch = components['schemas']['FolderRulePatch'];
export type FolderRuleDryRun = components['schemas']['FolderRuleDryRun'];
export type { FolderField, FolderOperator } from '#lib/folder-fields.ts';
export type DryRunFile = components['schemas']['DryRunFileOut'];
type ApiCondition = components['schemas']['FolderConditionBody'];

/** The fields a condition asks, in the order the editor offers them. */
export const FIELDS = Object.keys(FOLDER_FIELD_OPERATORS) as readonly FolderField[];

/** The longest value a condition on a file compares with (`FolderConditionBody.value`). */
export const FOLDER_VALUE_MAX = 500;

/** A comparison of a file's field in its words: a path "passt auf Muster". */
export const folderOperatorLabel = (field: FolderField, op: FolderOperator): string =>
	field === 'file_type' ? m.rule_op_is() : pathOperatorLabel(op);

/** A condition of a folder rule in the editor: a leaf of the tree every rule has. */
export interface FolderConditionNode {
	kind: 'condition';
	key: string;
	field: FolderField;
	op: FolderOperator;
	value: string;
}
export type FolderGroupNode = TreeGroup<FolderConditionNode>;

export interface FolderRuleForm {
	folderId: string;
	name: string;
	priority: string;
	/** The root may be empty: a rule without conditions takes every file. */
	conditions: FolderGroupNode;
	userId: string;
	spaceId: string;
	/** Whether the action "In Space ablegen" is there ("+ Aktion"). */
	space: boolean;
}

export function newCondition(field: FolderField = 'subfolder'): FolderConditionNode {
	return {
		kind: 'condition',
		key: nextKey(),
		field,
		op: FOLDER_FIELD_OPERATORS[field][0],
		value: field === 'file_type' ? 'pdf' : ''
	};
}

/** The condition after its field changed: a comparison the field takes, a type to choose. */
export function changeField(condition: FolderConditionNode, field: FolderField): void {
	const was = condition.field;
	condition.field = field;
	if (!FOLDER_FIELD_OPERATORS[field].includes(condition.op)) {
		condition.op = FOLDER_FIELD_OPERATORS[field][0];
	}
	if (field === 'file_type') condition.value = 'pdf';
	else if (was === 'file_type') condition.value = '';
}

function conditionFromApi(item: ApiCondition): FolderConditionNode {
	return { kind: 'condition', key: nextKey(), field: item.field, op: item.op, value: item.value };
}

function conditionToApi(item: FolderConditionNode): ApiCondition {
	return { field: item.field, op: item.op, value: item.value.trim() };
}

/** The tree of a stored rule's conditions; empty for one without (every file). */
export function treeOf(rule: Pick<FolderRule, 'conditions'>): FolderGroupNode {
	return rule.conditions
		? treeFromApi(rule.conditions as ApiTree<ApiCondition>, conditionFromApi)
		: newGroup<FolderConditionNode>('all', []);
}

export function canAddCondition(form: FolderRuleForm): boolean {
	return conditionsOf(form.conditions).length < TREE_LIMITS.conditions;
}

/** A subgroup in `group` stays within the depth limit and brings a condition with it. */
export function canAddGroup(form: FolderRuleForm, group: FolderGroupNode): boolean {
	return canAddCondition(form) && levelOf(form.conditions, group.key) < TREE_LIMITS.depth;
}

/** The form of a stored rule, or of a new one for `folderId`. */
export function formOf(rule: FolderRule | null, folderId = ''): FolderRuleForm {
	if (!rule) {
		return {
			folderId,
			name: '',
			priority: String(DEFAULT_PRIORITY),
			conditions: newGroup<FolderConditionNode>('all', [newCondition()]),
			userId: '',
			spaceId: '',
			space: false
		};
	}
	return {
		folderId: rule.folder_id,
		name: rule.name,
		priority: String(rule.priority),
		conditions: treeOf(rule),
		userId: rule.user_id,
		spaceId: rule.space_id ?? '',
		space: rule.space_id !== null
	};
}

/** The problems of the form in words, by key: `name`, `priority`, `folder`, `user`, `space`,
 * and the key of a condition or an empty group (as the document rules' `validate`). */
export function validate(form: FolderRuleForm, spaces?: readonly Space[]): Record<string, string> {
	const problems: Record<string, string> = {};
	const name = form.name.trim();
	if (name === '') problems.name = m.rule_error_name();
	else if (name.length > LIMITS.name) {
		problems.name = m.rule_error_text_long({ max: formatNumber(LIMITS.name) });
	}
	const priority = Number(form.priority);
	if (
		!Number.isInteger(priority) ||
		priority < LIMITS.priorityMin ||
		priority > LIMITS.priorityMax
	) {
		problems.priority = m.rule_error_priority();
	}
	if (form.folderId === '') problems.folder = m.rule_error_choose();
	if (form.userId === '') problems.user = m.rule_error_choose();
	// The space, where the spaces are known (the editor knows them; a check of the form alone does not).
	if (spaces && form.space && form.spaceId !== '') {
		const edits = spaces.some(
			(space) =>
				space.id === form.spaceId &&
				space.members.some((item) => item.user_id === form.userId && item.role === 'edit')
		);
		if (!edits) problems.space = m.rule_error_choose();
	}
	for (const group of emptyGroups(form.conditions, false)) {
		problems[group.key] = m.rule_error_group_empty();
	}
	for (const item of conditionsOf(form.conditions)) {
		const value = item.value.trim();
		if (value === '') problems[item.key] = m.rule_error_value();
		else if (value.length > FOLDER_VALUE_MAX) {
			problems[item.key] = m.rule_error_text_long({ max: formatNumber(FOLDER_VALUE_MAX) });
		} else if (item.op === 'matches' && !isPathPattern(value)) {
			problems[item.key] = m.rule_error_pattern();
		}
	}
	return problems;
}

/** Where the places the API names for a folder rule lie in its form, for the errors of a save
 * (`rules/errors.ts`): the key of the field, the condition or the group. */
export function folderRulePlaces(form: FolderRuleForm): Places {
	const fields: Record<string, string> = {
		name: 'name',
		priority: 'priority',
		folder_id: 'folder',
		user_id: 'user',
		space_id: 'space'
	};
	return {
		heads: [...Object.keys(fields), 'conditions'],
		keyAt(path) {
			const [head, ...rest] = partsOf(path);
			const field = own(fields, head);
			if (field) return field;
			return head === 'conditions' ? keyInTree(rest, form.conditions) : null;
		}
	};
}

/** Whether the form can be saved. */
export const complete = (form: FolderRuleForm): boolean => Object.keys(validate(form)).length === 0;

function body(form: FolderRuleForm) {
	return {
		name: form.name.trim(),
		priority: Number(form.priority),
		conditions: form.conditions.items.length
			? (treeToApi(form.conditions, conditionToApi) as FolderRuleCreate['conditions'])
			: null,
		user_id: form.userId,
		space_id: form.space && form.spaceId ? form.spaceId : null
	};
}

export function createBody(form: FolderRuleForm): FolderRuleCreate {
	return { folder_id: form.folderId, ...body(form) };
}

export function patchBody(form: FolderRuleForm): FolderRulePatch {
	return body(form);
}

/** A stored rule as the dry run takes it, in place of itself (`rule_id`). */
export function dryRunBody(rule: FolderRule): FolderRuleDryRun {
	return {
		folder_id: rule.folder_id,
		name: rule.name,
		priority: rule.priority,
		conditions: rule.conditions,
		user_id: rule.user_id,
		space_id: rule.space_id,
		rule_id: rule.id
	};
}

/** "1 Datei", "12 Dateien". */
export const filesCount = (count: number): string =>
	count === 1 ? m.folder_rule_files_one() : m.folder_rule_files({ count: formatNumber(count) });

export interface Names {
	user: (id: string | null | undefined) => string;
	space: (id: string | null | undefined) => string;
}

/** A condition in words ("Unterordner passt auf Muster **\/post"). */
export function conditionText(item: Pick<FolderConditionNode, 'field' | 'op' | 'value'>): string {
	const value =
		item.field === 'file_type'
			? fileTypeLabel(item.value)
			: item.op === 'matches'
				? item.value
				: quoted(item.value);
	return [FOLDER_FIELD_LABELS[item.field](), folderOperatorLabel(item.field, item.op), value].join(
		' '
	);
}

/** What the rule does: for whom, and where. */
export function actionTexts(rule: FolderRule, names: Names): string[] {
	const does = [m.mail_rule_summary_for({ name: names.user(rule.user_id) })];
	if (rule.space_id) does.push(m.mail_rule_summary_space({ name: names.space(rule.space_id) }));
	return does;
}

/** A rule in one line: its priority, its conditions, then what it does. */
export function summaryOf(rule: FolderRule, names: Names): string {
	const tree = treeOf(rule);
	const when = tree.items.length ? treeText(tree, conditionText) : m.folder_rule_every();
	return `${m.rule_priority_short({ priority: rule.priority })} · ${when} → ${actionTexts(rule, names).join(', ')}`;
}
