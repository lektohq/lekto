<script lang="ts">
	import type { Snippet } from 'svelte';
	import RowButtons from '#lib/components/rules/RowButtons.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { cn } from '#lib/utils.ts';

	// A row of a rule's conditions or actions, the same for document and mail rules: its label
	// (an action names its kind) with its help behind an info button (`info`), its fields, then moving it up and down where the order counts
	// (`moves`) and removing it where it may go (`onremove`), and its error below (`errorId`: the
	// id its fields name in `aria-describedby`). `name` says
	// which row it is ("Bedingung 2"): the buttons bear it in their names, as every icon button
	// of a list names its object, and show the plain word on hover. The focus stays with the
	// row when it moves or goes (`lib/rules/row-focus.ts`).
	let {
		key,
		label,
		info,
		name,
		error = null,
		errorId,
		moves = false,
		onup,
		ondown,
		onremove,
		children
	}: {
		key?: string | number;
		label?: string;
		info?: string;
		name?: string;
		error?: string | null;
		errorId?: string;
		/** Up and down: the order counts (a document rule's conditions and actions). */
		moves?: boolean;
		onup?: () => void;
		ondown?: () => void;
		onremove?: () => void;
		children: Snippet;
	} = $props();
</script>

<div
	class={cn(cardVariants({ size: 'sm', tone: 'inset' }), 'flex flex-col gap-2')}
	data-key={key}
	data-rule-row
>
	<div class="flex flex-wrap items-start gap-2">
		{#if label}
			<span class="flex w-full items-center gap-1 pt-2 text-sm font-medium sm:w-44">
				{label}{#if info}<InfoHint text={info} about={label} />{/if}
			</span>
		{/if}
		{@render children()}
		<RowButtons {name} {moves} {onup} {ondown} {onremove} />
	</div>
	{#if error}<Field.Error id={errorId}>{error}</Field.Error>{/if}
</div>
