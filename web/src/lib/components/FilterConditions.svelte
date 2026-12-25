<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
	import { untrack } from 'svelte';
	import ConditionGroup, { type RowMoves } from '#lib/components/rules/ConditionGroup.svelte';
	import ConditionRow from '#lib/components/rules/ConditionRow.svelte';
	import { coalesced, LIST_PAUSE_MS } from '#lib/coalesce.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { conditionsOfRef, holdChanges, sealConditions } from '#lib/filter-conditions.svelte.ts';
	import {
		asRule,
		completeTree,
		conditionsOfTree,
		FILTER_CONDITION_FIELDS,
		isComplete,
		newFilterCondition,
		newTree,
		treeOf,
		type FilterNode,
		type FilterTree
	} from '#lib/filter-tree.ts';
	import type { Filters } from '#lib/filters.ts';
	import { latest } from '#lib/latest.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { conditionsOf, levelOf, TREE_LIMITS } from '#lib/rules/tree.ts';

	// The conditions of the filters in their dialog (web/DESIGN.md, "Filter bar"): the tree of
	// the rules' editor (`ConditionGroup`, `ConditionRow`) on what the rows have no value for, a
	// lens too, no pattern. A complete condition applies at once: the complete ones are sealed
	// into their reference (`sealConditions`) a moment after the last change, and the filters
	// take it; a half one waits. What the API refuses it says under the tree, or by a toast where the
	// dialog has closed by then.
	let {
		filters,
		lookup,
		lenses,
		onchange
	}: {
		filters: Filters;
		lookup: Lookup;
		lenses: readonly { id: string; name: string }[];
		/** Done once `filters` hold them. */
		onchange: (filters: Filters) => unknown;
	} = $props();

	// The conditions of the filters (the panel opens the dialog once the API has told them): null
	// where they cannot be read, undefined where there are none.
	const known = $derived(filters.conditions ? conditionsOfRef(filters.conditions) : undefined);
	// The tree as they stood when the dialog opened, then the user's.
	let tree = $state<FilterTree>(untrack(() => (known ? treeOf(known) : newTree())));
	let problem = $state<string | null>(null);
	// What the filters last took, as JSON: a change that leaves it is no new reference.
	let applied = untrack(() => JSON.stringify(currentConditions()));

	function currentConditions() {
		const complete = completeTree(tree, lookup.fields);
		return complete ? conditionsOfTree(complete) : null;
	}

	const apply = coalesced(() => holdChanges(seal()), LIST_PAUSE_MS);
	// The answer of an earlier call of `seal`, come late, is dropped.
	const begin = latest();
	// Whether the dialog has closed: what the API refuses after that has no tree to stand under.
	let closed = false;
	// The reference the filters last took from the dialog, at first the one it opened with.
	let taken = untrack(() => filters.conditions);
	// Whether the conditions of the filters are still those a seal set off from, or those the
	// dialog set last (the filters may follow late): else something else changed them meanwhile
	// (a chip, a lens, Reset), also once the dialog has closed, and the answer is not taken.
	const ours = (from: string | null) => filters.conditions === from || filters.conditions === taken;
	async function seal() {
		const conditions = currentConditions();
		const json = JSON.stringify(conditions);
		const current = begin();
		if (json === applied) return;
		const from = filters.conditions;
		try {
			const ref = await sealConditions(conditions);
			if (!current() || !ours(from)) return;
			applied = json;
			problem = null;
			taken = ref;
			// On the filters as they stand now: what changed beside them meanwhile stays.
			await onchange({ ...filters, conditions: ref });
		} catch (error) {
			if (!current() || !ours(from)) return;
			// Under the tree while it is there; a toast once the dialog has closed.
			if (closed) reportError(error);
			else problem = describeError(error);
		}
	}
	// Every change of the tree, deep: the complete conditions apply a moment later.
	$effect(() => {
		JSON.stringify(tree);
		apply();
	});
	// A condition completed a moment before the dialog closes is sealed at once, not lost.
	$effect(() => () => {
		closed = true;
		apply.flush();
	});

	/** Lets every condition go; the answer of a seal already asked is not taken. For the panel to
	 * call as it clears the conditions of the filters, which follow a moment later. */
	export function clear() {
		tree = newTree();
		problem = null;
		taken = null;
		applied = JSON.stringify(null);
		begin();
	}

	const count = $derived(conditionsOf(tree).length);
	const waiting = $derived(
		conditionsOf(tree).some((node) => !isComplete(node as FilterNode, lookup.fields))
	);
	const errors = $derived<Record<string, string>>(problem ? { [tree.key]: problem } : {});
</script>

{#snippet row(condition: FilterNode, moves: RowMoves)}
	<ConditionRow
		bind:condition={() => asRule(condition), (next) => Object.assign(condition, next)}
		{lookup}
		subjects={FILTER_CONDITION_FIELDS}
		{lenses}
		{...moves}
	/>
{/snippet}

<div class="flex flex-col gap-2">
	{#if known === null}
		<p class="text-sm text-muted-foreground">{m.filter_conditions_unreadable()}</p>
	{/if}
	<ConditionGroup
		bind:group={tree}
		root
		{errors}
		{row}
		newCondition={newFilterCondition}
		canAddCondition={count < TREE_LIMITS.conditions}
		canAddGroup={(group) =>
			count < TREE_LIMITS.conditions && levelOf(tree, group.key) < TREE_LIMITS.depth}
		empty={m.filter_conditions_empty()}
	/>
	{#if waiting}
		<p class="text-sm text-muted-foreground">{m.filter_conditions_waiting()}</p>
	{/if}
</div>
