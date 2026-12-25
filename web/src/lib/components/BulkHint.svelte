<script lang="ts">
	import type { Snippet } from 'svelte';
	import { bulkResult } from '#lib/bulk.ts';
	import type { BulkRun } from '#lib/bulk.svelte.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Progress } from '#lib/components/ui/progress/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';

	// What the selection bar says of an action on many (web/DESIGN.md, "Choosing many"): how far
	// it has come while it runs; afterwards what it did where it skipped documents, with the way
	// to them, until the next one starts; then the bar's own words on the choice (`children`).
	let { run, children }: { run: BulkRun; children?: Snippet } = $props();

	const operation = $derived(run.operation);
	const last = $derived(run.last);
	const running = $derived(
		operation &&
			m.bulk_running({
				done: formatNumber(operation.done),
				total: formatNumber(operation.total)
			})
	);
</script>

{#if operation && running}
	<span class="flex min-w-0 items-center gap-3">
		<Progress
			value={operation.done}
			max={Math.max(operation.total, 1)}
			class="max-w-48"
			aria-label={running}
		/>
		<span aria-live="polite">{running}</span>
	</span>
{:else}
	{#if last}
		<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
			<span>
				{bulkResult(last)} · {m.bulk_skipped({ count: formatNumber(last.skipped.length) })}
			</span>
			<Button variant="link" size="inline" onclick={() => (run.skipped = last)}>
				{m.bulk_details()}
			</Button>
		</span>
	{/if}
	{@render children?.()}
{/if}
