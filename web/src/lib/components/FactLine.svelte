<script lang="ts" module>
	export interface Fact {
		text: string;
		/** Said in full as its tooltip (a title pattern). */
		tooltip?: string;
	}
</script>

<script lang="ts">
	import Tip from '#lib/components/Tip.svelte';

	// What else a master data item holds, in one line: the facts with a dot between them (a comma
	// to a screen reader), "2 Kennungen · 1 Thema" (web/DESIGN.md, "Master data tabs").
	let { facts }: { facts: readonly Fact[] } = $props();
</script>

{#each facts as fact, index (index)}
	{#if index > 0}<span class="relative">
			<span class="sr-only">, </span><span class="px-1.5" aria-hidden="true">·</span>
		</span>{/if}<Tip text={fact.tooltip}>
		{#snippet children(props)}<span {...props}>{fact.text}</span>{/snippet}
	</Tip>
{/each}
