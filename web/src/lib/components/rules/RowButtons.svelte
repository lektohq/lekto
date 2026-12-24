<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import IconButton from '#lib/components/IconButton.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { moveKeepingFocus, removeKeepingFocus } from '#lib/rules/row-focus.ts';

	// The buttons at the end of a row or a group of a rule: up and down where the order counts
	// (`moves`), pale at the ends of the list, and remove where it may go (`onremove`). They bear
	// the row's `name` ("Bedingung 2") and show the plain word on hover. The focus stays with the
	// row when it moves or goes (`lib/rules/row-focus.ts`, by `data-row`).
	let {
		name,
		moves = false,
		onup,
		ondown,
		onremove
	}: {
		name?: string;
		moves?: boolean;
		onup?: () => void;
		ondown?: () => void;
		onremove?: () => void;
	} = $props();
</script>

{#if moves || onremove}
	<div class="ml-auto flex gap-0.5">
		{#if moves}
			<IconButton
				data-row="up"
				label={name ? m.rule_move_up_of({ name }) : m.rule_move_up()}
				hint={m.rule_move_up()}
				disabled={!onup}
				onclick={(event) => void moveKeepingFocus(event.currentTarget, () => onup?.())}
			>
				<ArrowUp aria-hidden="true" />
			</IconButton>
			<IconButton
				data-row="down"
				label={name ? m.rule_move_down_of({ name }) : m.rule_move_down()}
				hint={m.rule_move_down()}
				disabled={!ondown}
				onclick={(event) => void moveKeepingFocus(event.currentTarget, () => ondown?.())}
			>
				<ArrowDown aria-hidden="true" />
			</IconButton>
		{/if}
		{#if onremove}
			<IconButton
				data-row="remove"
				label={name ? m.rule_remove_of({ name }) : m.rule_remove()}
				hint={m.rule_remove()}
				onclick={(event) => void removeKeepingFocus(event.currentTarget, onremove)}
			>
				<Trash2 aria-hidden="true" />
			</IconButton>
		{/if}
	</div>
{/if}
