<script lang="ts">
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { describeError } from '#lib/errors.ts';
	import type { PagedList } from '#lib/paging.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// The end of a list that grows (web/DESIGN.md, "Lists"): "Mehr laden" while there is more, or
	// why the next page did not load, with a way to ask for it again. The list above stays.
	let {
		list,
		onmore = () => void list.more()
	}: {
		list: PagedList<unknown>;
		/** Load the next page, where the page does more than that. */
		onmore?: () => void;
	} = $props();
</script>

{#if list.error}
	<LoadProblem problem={describeError(list.error)} onretry={onmore} />
{:else if list.hasMore}
	<div class="flex justify-center">
		<Button variant="outline" busy={list.loading} onclick={onmore}>{m.load_more()}</Button>
	</div>
{/if}
