<script lang="ts">
	// Why it is built so: `.knowledge/architecture/web-ui.md`.
	import { TONE_TEXT } from '#lib/tones.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { progress, type NodeState, type Processing } from '#lib/pipeline.ts';
	import { cn } from '#lib/utils.ts';

	// How far the processing of a document is: a segment per node of the graph, in its order,
	// done (by outcome), running (pulsing), waiting or skipped; no percentage. With `href`, the
	// bar leads to the log.
	let {
		processing,
		href = null,
		compact = false,
		class: className = ''
	}: {
		processing: Processing;
		href?: string | null;
		/** A thin bar without its text (lists, cards). */
		compact?: boolean;
		class?: string;
	} = $props();

	const counted = $derived(progress(processing));
	const now = $derived(
		counted.running.length > 0
			? m.doc_processing({
					node: counted.running.map((node) => NODE_LABELS[node]()).join(', '),
					done: formatNumber(counted.done),
					total: formatNumber(counted.total)
				})
			: m.upload_progress({ done: formatNumber(counted.done), total: formatNumber(counted.total) })
	);

	function tone(state: NodeState): string {
		switch (state.status) {
			case 'running':
			case 'delegated':
				return 'motion-safe:animate-pulse bg-primary/50';
			case 'skipped':
				return 'bg-muted-foreground/25';
			case 'waiting':
				return 'bg-muted';
			case 'done':
				return state.outcome === 'failed'
					? 'bg-destructive'
					: state.outcome === 'uncertain'
						? `bg-current ${TONE_TEXT.yellow}`
						: 'bg-primary';
		}
	}
</script>

{#snippet bar()}
	<span
		role="progressbar"
		aria-label={m.processing_progress()}
		aria-valuemin={0}
		aria-valuemax={counted.total}
		aria-valuenow={counted.done}
		aria-valuetext={now}
		class={cn('flex w-full gap-0.5', compact ? 'h-1' : 'h-1.5')}
	>
		{#each processing.nodes as state (state.node)}
			<span class={cn('h-full min-w-1 flex-1 rounded-full transition-colors', tone(state))}></span>
		{/each}
	</span>
{/snippet}

<span class={cn('flex min-w-0 flex-col gap-1', className)}>
	{#if href}
		<!-- The bar is 6 px tall: its hit area reaches 24 px with a mouse and 44 px on a phone. -->
		<a
			{href}
			class="relative block rounded-full py-1 after:absolute after:inset-x-0 after:-inset-y-1.5 hover:opacity-80 max-sm:after:-inset-y-4"
			aria-label={now}
		>
			{@render bar()}
		</a>
	{:else}
		{@render bar()}
	{/if}
	{#if !compact}
		<span class="text-sm text-muted-foreground" role="status">{now}</span>
	{/if}
</span>
