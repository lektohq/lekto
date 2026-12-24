<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import Clock from '@lucide/svelte/icons/clock';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import { dueDay, dueText, type CardLine, type Due } from '#lib/card-fields.ts';
	import { TONE_TEXT } from '#lib/tones.ts';

	// The fields a lens shows on a card (`card-fields.ts`): an amount with its deadline on one
	// line, the others as name and value. The deadline says how soon in words, red with a
	// warning once passed, yellow with a clock when due soon; the day is read out with them. In a
	// narrow card what does not fit wraps rather than being cut.
	let { lines }: { lines: readonly CardLine[] } = $props();
</script>

{#snippet deadline(due: Due, name: string)}
	<span
		class={[
			'inline-flex shrink-0 items-center gap-1 tabular-nums',
			due.state === 'overdue' && ['font-semibold', TONE_TEXT.red],
			due.state === 'soon' && ['font-semibold', TONE_TEXT.yellow],
			due.state === 'later' && 'text-muted-foreground'
		]}
	>
		{#if due.state === 'overdue'}
			<TriangleAlert class="size-3.5" aria-hidden="true" />
		{:else if due.state === 'soon'}
			<Clock class="size-3.5" aria-hidden="true" />
		{/if}
		<span class="sr-only">{name}:</span>
		{dueText(due)}
		{#if dueDay(due)}<span class="sr-only">, {dueDay(due)}</span>{/if}
	</span>
{/snippet}

{#if lines.length > 0}
	<div class="flex min-w-0 flex-col gap-1 text-sm">
		{#each lines as line, index (index)}
			{#if line.kind === 'pay'}
				<div class="flex min-w-0 flex-wrap items-center justify-between gap-x-2 gap-y-0.5">
					<span class="font-semibold tabular-nums">{line.amount ?? ''}</span>
					{#if line.due}{@render deadline(line.due, line.dueName)}{/if}
				</div>
			{:else}
				<div class="flex min-w-0 flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
					<span class="text-muted-foreground">{line.name}</span>
					{#if line.due}
						{@render deadline(line.due, line.name)}
					{:else}
						<span class="ml-auto min-w-0 text-right break-words tabular-nums">{line.text}</span>
					{/if}
				</div>
			{/if}
		{/each}
	</div>
{/if}
