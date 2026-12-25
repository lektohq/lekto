<script lang="ts">
	import { Button } from '#lib/components/ui/button/index.ts';
	import { bulkResult } from '#lib/bulk.ts';
	import type { BulkRun } from '#lib/bulk.svelte.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';

	// What the last action of `run` did and how many it skipped, with "Details", in the hint of
	// its bar until the next one starts (web/DESIGN.md, "Choosing many"); nothing where it
	// skipped none.
	let { run }: { run: BulkRun } = $props();
</script>

{#if run.last}
	<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
		<span>
			{bulkResult(run.last)}
			{m.bulk_skipped({ count: formatNumber(run.last.skipped.length) })}
		</span>
		<Button variant="link" size="inline" onclick={() => run.details()}>
			{m.bulk_details()}
		</Button>
	</span>
{/if}
