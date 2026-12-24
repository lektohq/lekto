<script lang="ts">
	import type { Snippet } from 'svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';

	// What a panel shows in place of its content (web/DESIGN.md, "States"): the problem of its
	// load (with a way to try again), that it is loading, or that there is nothing to list
	// (`empty`, the words for it); else the content, `children`. Inside a card or a dialog the
	// words for nothing are smaller (`size`, as `EmptyNote`). Where what was read before stays
	// under the problem of a failed reload, the panel draws its content itself, below this one
	// without `children`.
	let {
		problem,
		loading,
		empty = null,
		size = 'md',
		onretry,
		children
	}: {
		problem: string | null;
		loading: boolean;
		empty?: string | null;
		size?: 'md' | 'sm' | 'line';
		onretry: () => void;
		children?: Snippet;
	} = $props();
</script>

{#if problem}
	<LoadProblem {problem} {onretry} />
{:else if loading}
	<Loading />
{:else if empty !== null}
	<EmptyNote compact {size}>{empty}</EmptyNote>
{:else}
	{@render children?.()}
{/if}
