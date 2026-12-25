/**
 * The conditions of the filters as their dialog edits them and the chips of the bar show them
 * (web/DESIGN.md, "Filter bar"): the tree of the rules' conditions (`rules/tree.ts`,
 * `ConditionNode`) on what the rows have no value for, a lens among them; no text, which the
 * search finds, and no pattern (`FilterField` of the API). A condition is complete when the
 * rules' editor would save it; only complete ones apply.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */
import Bookmark from '@lucide/svelte/icons/bookmark';
import Folder from '@lucide/svelte/icons/folder';
import Hash from '@lucide/svelte/icons/hash';
import Link2 from '@lucide/svelte/icons/link-2';
import ListTree from '@lucide/svelte/icons/list-tree';
import Mail from '@lucide/svelte/icons/mail';
import Route from '@lucide/svelte/icons/route';
import Type from '@lucide/svelte/icons/type';
import type { Component } from 'svelte';
import type { FilterCondition, FilterConditions } from '#lib/filter-conditions.svelte.ts';
import { FIELD_TYPE_LOOK } from '#lib/field-type-look.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { describeCondition } from '#lib/rules/describe.ts';
import {
	checkCondition,
	CONDITION_FIELDS,
	newCondition,
	sourceOf,
	type ConditionField,
	type ConditionNode,
	type FieldInfo,
	type Operator
} from '#lib/rules/model.ts';
import {
	isGroup,
	newGroup,
	nextKey,
	treeFromApi,
	treeText,
	treeToApi,
	type ApiTree,
	type TreeGroup
} from '#lib/rules/tree.ts';

/** A lens as a condition: its documents (`is`) or the others (`is_not`). */
export const LENS = 'lens';
export type LensOp = 'is' | 'is_not';
export const LENS_OPS: readonly LensOp[] = ['is', 'is_not'];

/** A condition of the filters: one of a rule's, or a lens. */
export type FilterNode = Omit<ConditionNode, 'field' | 'op'> & {
	field: ConditionField | typeof LENS;
	op: Operator | 'is_not';
};
export type FilterTree = TreeGroup<FilterNode>;

/** What a condition of the filters may look at besides a lens: the resubmission and the
 * retention date, a field, a fact, the documents it refers to, the channel, the mail and the
 * folder it came with. The document date has the period, the state hidden the row "Status". */
export const FILTER_CONDITION_FIELDS: readonly ConditionField[] = CONDITION_FIELDS.filter(
	(field) =>
		field === 'resubmission' ||
		field === 'retention' ||
		field === 'field' ||
		field === 'fact' ||
		field === 'relation' ||
		field === 'channel' ||
		sourceOf(field) !== null
);

export function isLens(node: FilterNode): boolean {
	return node.field === LENS;
}

/** A condition of a rule's kind: what the rules' parts take (never a lens). */
export function asRule(node: FilterNode): ConditionNode {
	return node as ConditionNode;
}

export function newFilterCondition(): FilterNode {
	return newCondition('field');
}

/** `node` turned into a condition on a lens, its documents to start with. */
export function toLens(node: FilterNode): void {
	node.field = LENS;
	node.op = 'is';
	node.value = '';
	node.fieldId = null;
	node.factKind = null;
	node.caseSensitive = false;
	node.path = null;
}

export function treeOf(conditions: FilterConditions): FilterTree {
	return treeFromApi(conditions as ApiTree<FilterCondition>, (condition): FilterNode => ({
		kind: 'condition',
		key: nextKey(),
		field: condition.field as FilterNode['field'],
		op: condition.op as FilterNode['op'],
		value: structuredClone(condition.value ?? null) as FilterNode['value'],
		fieldId: condition.field_id ?? null,
		caseSensitive: false,
		path: null,
		factKind: condition.fact_kind ?? null
	}));
}

export function conditionsOfTree(tree: FilterTree): FilterConditions {
	return treeToApi(tree, (node) => ({
		field: node.field,
		op: node.op,
		value: plain(node.value),
		...(node.field === 'field' ? { field_id: node.fieldId } : {}),
		...(node.field === 'fact' ? { fact_kind: node.factKind } : {})
	})) as FilterConditions;
}

/** A value as plain data: the editor's values are reactive proxies. */
function plain<T>(value: T): T {
	return value === null || typeof value !== 'object' ? value : JSON.parse(JSON.stringify(value));
}

/** Whether `node` is complete: a lens chosen, or what the rules' editor would save. */
export function isComplete(node: FilterNode, fields: readonly FieldInfo[]): boolean {
	if (isLens(node)) return typeof node.value === 'string' && node.value !== '';
	return checkCondition(asRule(node), fields) === null;
}

/** The tree with only its complete conditions, groups left empty by that dropped; null where
 * nothing is left: what applies while the dialog is open (a half condition waits). */
export function completeTree(tree: FilterTree, fields: readonly FieldInfo[]): FilterTree | null {
	const items = tree.items.flatMap((item): (FilterNode | FilterTree)[] => {
		if (!isGroup(item)) return isComplete(item, fields) ? [item] : [];
		const inner = completeTree(item, fields);
		return inner ? [inner] : [];
	});
	return items.length > 0 ? { ...tree, items } : null;
}

/** An empty tree to start from: all of one condition. */
export function newTree(): FilterTree {
	return newGroup<FilterNode>('all', [newFilterCondition()]);
}

/** A condition in words: "Betrag ist größer als 100,00 €", "In Lens „Zu bezahlen“". */
export function describeFilter(
	node: FilterNode,
	lookup: Lookup | null,
	lensName: (id: string) => string
): string {
	if (isLens(node)) {
		const name = typeof node.value === 'string' ? lensName(node.value) : '';
		return node.op === 'is_not' ? m.filter_lens_not_in({ name }) : m.filter_lens_in({ name });
	}
	return describeCondition(asRule(node), lookup);
}

/** The icon of what a condition looks at: a field's by its data type, a fact, a reference to
 * documents, the channel, the mail, the folder, a lens. */
export function conditionIcon(node: FilterNode, lookup: Lookup | null): Component {
	if (isLens(node)) return Bookmark;
	const field = node.field as ConditionField;
	if (field === 'field') {
		const type = lookup?.fields.find((entry) => entry.id === node.fieldId)?.data_type;
		return type ? FIELD_TYPE_LOOK[type].icon : Type;
	}
	if (field === 'fact') return Hash;
	if (field === 'relation') return Link2;
	if (field === 'channel') return Route;
	return sourceOf(field) === 'mail' ? Mail : Folder;
}

/** An item of the conditions: one of them, or a group. */
export type ConditionItem = FilterCondition | FilterConditions;

/** One chip of the conditions: its words, its icon, and the item it stands for; none where it
 * stands for all of them. */
export interface ConditionPart {
	key: string;
	name: string;
	icon: Component;
	item?: ConditionItem;
}

/** The conditions as the chips of the bar: each item of a root "all" its own chip (a group
 * one, in words); a root of "any" or one turned around one chip for all. */
export function conditionParts(
	conditions: FilterConditions,
	lookup: Lookup | null,
	lensName: (id: string) => string
): ConditionPart[] {
	const tree = treeOf(conditions);
	const describe = (node: FilterNode) => describeFilter(node, lookup, lensName);
	if (tree.mode !== 'all' || tree.negate) {
		return [{ key: 'conditions', name: treeText(tree, describe), icon: ListTree }];
	}
	return itemsOf(conditions).map((item, index) => {
		const node = tree.items[index];
		return {
			key: `conditions:${index}`,
			name: isGroup(node) ? treeText(node, describe, true) : describe(node),
			icon: isGroup(node) ? ListTree : conditionIcon(node, lookup),
			item
		};
	});
}

/** The condition that a document has a value for the field `id`: what the search of the bar
 * takes for a field (`FilterSearch`). */
export function fieldPresent(id: string): FilterCondition {
	return { field: 'field', op: 'present', field_id: id, value: null };
}

/** An item as the editor would write it, to compare with another whatever the API adds to it. */
const itemKey = (item: ConditionItem) =>
	JSON.stringify(conditionsOfTree(treeOf({ all: [item], not: false })));

/** The items of a root "all", each to let go by itself; none of any other root. */
const itemsOf = (conditions: FilterConditions | null): readonly ConditionItem[] =>
	conditions !== null && 'all' in conditions && !conditions.not ? conditions.all : [];

/** Whether `item` is an item of its own of a root "all". */
export function holdsCondition(conditions: FilterConditions | null, item: ConditionItem): boolean {
	const key = itemKey(item);
	return itemsOf(conditions).some((each) => itemKey(each) === key);
}

/** The conditions with `condition` too: a root "all" takes it, any other root goes with it into
 * a new one; the same where they hold it. */
export function withCondition(
	conditions: FilterConditions | null,
	condition: FilterCondition
): FilterConditions {
	if (conditions === null) return { all: [condition], not: false };
	if (holdsCondition(conditions, condition)) return conditions;
	if ('all' in conditions && !conditions.not) {
		return { all: [...conditions.all, condition], not: false };
	}
	return { all: [conditions, condition], not: false };
}

/** The conditions without `item` as an item of a root "all"; null where none is left, the same
 * where they do not hold it. */
export function withoutCondition(
	conditions: FilterConditions | null,
	item: ConditionItem
): FilterConditions | null {
	if (!holdsCondition(conditions, item)) return conditions;
	const key = itemKey(item);
	const rest = itemsOf(conditions).filter((each) => itemKey(each) !== key);
	return rest.length > 0 ? { all: [...rest], not: false } : null;
}
