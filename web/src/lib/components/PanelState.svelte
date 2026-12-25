<script lang="ts">
	import type { Snippet } from 'svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';

	// The states of a panel or a page (web/DESIGN.md, "States"): it is `loading` while nothing is
	// read, there is nothing to list (`empty`, the words for it), or its content, `children`. The
	// `problem` of its load, with a way to try again where that can help, stands above what was read
	// before, and alone while nothing is. Inside a card or a dialog the words for nothing are
	// smaller (`size`, as `EmptyNote`). A panel whose content is to know that it is read draws it
	// itself, below this one.
	let {
		problem,
		loading,
		empty = null,
		size = 'md',
		onretry,
		children
	}: {
		problem: string | null;
		/** Nothing is read yet. */
		loading: boolean;
		empty?: string | null;
		size?: 'md' | 'sm' | 'line';
		onretry?: () => void;
		children?: Snippet;
	} = $props();
</script>

{#if problem}
	<LoadProblem {problem} {onretry} />
{/if}
{#if loading}
	{#if !problem}<Loading />{/if}
{:else if empty !== null}
	<EmptyNote compact {size}>{empty}</EmptyNote>
{:else}
	{@render children?.()}
{/if}
