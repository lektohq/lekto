/**
 * What the rules of an intake channel share, a mail rule's (`#lib/mail-rules.ts`) and a folder
 * rule's (`#lib/folder-rules.ts`): the head of their form and its check, the person and the
 * space they file for, where the API's errors lie, the bodies of a save and a dry run, a rule in
 * one line. Each channel adds its conditions and its actions.
 */
import { formatNumber } from '#lib/i18n.ts';
import type { Space } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { keyInTree, partsOf, type Places } from '#lib/rules/errors.ts';
import { LIMITS } from '#lib/rules/model.ts';
import {
	conditionsOf,
	emptyGroups,
	levelOf,
	newGroup,
	treeFromApi,
	treeText,
	treeToApi,
	TREE_LIMITS,
	type ApiTree,
	type TreeCondition,
	type TreeGroup
} from '#lib/rules/tree.ts';
import { own } from '#lib/utils.ts';

/** What the form of every intake rule has. */
export interface IntakeRuleForm<C extends TreeCondition> {
	name: string;
	priority: string;
	/** The root may be empty: a rule without conditions takes every item. */
	conditions: TreeGroup<C>;
	userId: string;
	spaceId: string;
}

/** What a channel says of its form: its place (`mailbox`, `folder`; `mailbox_id` in the API)
 * and whether one is chosen, whether the rule takes something for a person, and whether the
 * action "In Space ablegen" is there. */
export interface IntakeHead {
	place: string;
	placed: boolean;
	takes: boolean;
	space: boolean;
}

/** The names a rule shows: a person, a space. */
export interface Names {
	user: (id: string | null | undefined) => string;
	space: (id: string | null | undefined) => string;
}

/** Whether the person edits the space. */
export const editsSpace = (userId: string, space: Space): boolean =>
	space.members.some((item) => item.user_id === userId && item.role === 'edit');

/** The tree of a stored rule's conditions; empty for one without (every item). */
export function conditionTree<A extends { field: unknown }, C extends TreeCondition>(
	conditions: object | null | undefined,
	condition: (item: A) => C
): TreeGroup<C> {
	return conditions ? treeFromApi(conditions as ApiTree<A>, condition) : newGroup<C>('all', []);
}

export function canAddCondition<C extends TreeCondition>(
	form: Pick<IntakeRuleForm<C>, 'conditions'>
): boolean {
	return conditionsOf(form.conditions).length < TREE_LIMITS.conditions;
}

/** A subgroup in `group` stays within the depth limit and brings a condition with it. */
export function canAddGroup<C extends TreeCondition>(
	form: Pick<IntakeRuleForm<C>, 'conditions'>,
	group: TreeGroup<C>
): boolean {
	return canAddCondition(form) && levelOf(form.conditions, group.key) < TREE_LIMITS.depth;
}

/** The problems of the head in words, by key: `name`, `priority`, the place, `user`, `space`,
 * and the key of an empty group (as the document rules' `validate`). */
export function headProblems<C extends TreeCondition>(
	form: IntakeRuleForm<C>,
	head: IntakeHead,
	spaces?: readonly Space[]
): Record<string, string> {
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
	if (!head.placed) problems[head.place] = m.rule_error_choose();
	if (head.takes && form.userId === '') problems.user = m.rule_error_choose();
	// The space, where the spaces are known (the editor knows them; a check of the form alone does not).
	if (spaces && head.space && form.spaceId !== '') {
		const edits = spaces.some(
			(space) => space.id === form.spaceId && editsSpace(form.userId, space)
		);
		if (!edits) problems.space = m.rule_error_choose();
	}
	for (const group of emptyGroups(form.conditions, false)) {
		problems[group.key] = m.rule_error_group_empty();
	}
	return problems;
}

/** Whether a form whose problems `validate` names can be saved. */
export const completeBy =
	<F>(validate: (form: F) => Record<string, string>) =>
	(form: F): boolean =>
		Object.keys(validate(form)).length === 0;

/** Where the places the API names for an intake rule lie in its form, for the errors of a save
 * (`rules/errors.ts`): the key of the field, the condition or the group; `more` names the
 * channel's other places and the key at one. */
export function intakeRulePlaces<C extends TreeCondition>(
	form: Pick<IntakeRuleForm<C>, 'conditions'>,
	place: string,
	more: { heads: readonly string[]; keyAt?: (head: string, rest: string[]) => string | null } = {
		heads: []
	}
): Places {
	const fields: Record<string, string> = {
		name: 'name',
		priority: 'priority',
		[`${place}_id`]: place,
		user_id: 'user',
		space_id: 'space'
	};
	return {
		heads: [...Object.keys(fields), ...more.heads, 'conditions'],
		keyAt(path) {
			const [head, ...rest] = partsOf(path);
			const field = own(fields, head);
			if (field) return field;
			if (head === 'conditions') return keyInTree(rest, form.conditions);
			return more.keyAt?.(head, rest) ?? null;
		}
	};
}

/** What a save sends of the head: the name, the priority, the conditions (none for every
 * item) and the space where it is there. */
export function headBody<C extends TreeCondition, A>(
	form: IntakeRuleForm<C>,
	head: Pick<IntakeHead, 'space'>,
	condition: (item: C) => A
) {
	return {
		name: form.name.trim(),
		priority: Number(form.priority),
		conditions: form.conditions.items.length ? treeToApi(form.conditions, condition) : null,
		space_id: head.space && form.spaceId ? form.spaceId : null
	};
}

/** What the dry run takes of a stored rule's head, in place of the rule itself (`rule_id`). */
export function dryRunHead<
	R extends {
		id: string;
		name: string;
		priority: number;
		conditions?: unknown;
		user_id: string | null;
		space_id: string | null;
	}
>(
	rule: R
): Pick<R, 'name' | 'priority' | 'conditions' | 'user_id' | 'space_id'> & {
	rule_id: string;
} {
	return {
		name: rule.name,
		priority: rule.priority,
		conditions: rule.conditions,
		user_id: rule.user_id,
		space_id: rule.space_id,
		rule_id: rule.id
	};
}

/** A rule in one line: its priority, its conditions (`every` for none), then what it does. */
export function summaryLine<C extends TreeCondition>(
	priority: number,
	tree: TreeGroup<C>,
	condition: (item: C) => string,
	every: () => string,
	does: readonly string[]
): string {
	const when = tree.items.length ? treeText(tree, condition) : every();
	return `${m.rule_priority_short({ priority })} · ${when} → ${does.join(', ')}`;
}
