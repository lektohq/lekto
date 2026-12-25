<script lang="ts">
	import FoldedGroup from '#lib/components/FoldedGroup.svelte';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { m } from '#lib/paraglide/messages.js';

	// The values of a chart as text (web/DESIGN.md, "Charts"): a table folded away below it, a row
	// for each of its points, the latest first.
	let {
		label,
		columns,
		rows
	}: {
		/** What the chart shows, as its name says it. */
		label: string;
		/** The heads: of the points, then of each value. */
		columns: readonly string[];
		/** The points in the order of the chart. */
		rows: readonly { key: string | number; name: string; values: readonly string[] }[];
	} = $props();
</script>

{#if rows.length > 0}
	<FoldedGroup class="mt-3" count={m.chart_as_table()} hint={m.chart_as_table_hint()}>
		<Table.Root {label}>
			<Table.Header>
				<Table.Row>
					{#each columns as column, index (index)}
						<Table.Head scope="col" class={index > 0 ? 'text-right' : ''}>{column}</Table.Head>
					{/each}
				</Table.Row>
			</Table.Header>
			<Table.Body>
				{#each rows.toReversed() as row (row.key)}
					<Table.Row>
						<Table.Head scope="row" class="text-sm text-foreground">{row.name}</Table.Head>
						{#each row.values as value, index (index)}
							<Table.Cell class="text-right tabular-nums">{value}</Table.Cell>
						{/each}
					</Table.Row>
				{/each}
			</Table.Body>
		</Table.Root>
	</FoldedGroup>
{/if}
