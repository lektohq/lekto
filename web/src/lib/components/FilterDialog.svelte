<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import type { Snippet } from 'svelte';
	import { BAR_ACTION } from '#lib/components/PhoneEditorBar.svelte';
	import PhoneSheet from '#lib/components/PhoneSheet.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { LAYER_BODY } from '#lib/components/ui/layer-look.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';

	// Every value of one kind of the filters (web/DESIGN.md, "Filter bar"): the dialog the "›" of
	// a row opens, `lg` for the room of two columns; on a phone a sheet from the bottom, as every
	// choice from many is there ("Dialogs, sheets, editors"). Choices apply at once; the head
	// says how many documents the choice leaves (`count`, none while unknown). "Auswahl leeren"
	// lets go of this kind's values, "Fertig" closes.
	let {
		open = $bindable(false),
		title,
		count,
		onclear,
		children
	}: {
		open?: boolean;
		title: string;
		/** How many documents the filters leave; null while unknown. */
		count: number | null;
		/** Lets go of this kind's values; none: nothing of it is chosen. */
		onclear?: () => void;
		children: Snippet;
	} = $props();

	const finish = () => (open = false);
</script>

{#snippet counted()}
	{#if count !== null}
		<p class="text-sm text-muted-foreground tabular-nums" aria-live="polite">
			{m.filter_dialog_count({ count: formatNumber(count) })}
		</p>
	{/if}
{/snippet}

{#snippet clear()}
	<Button variant="ghost" disabled={!onclear} onclick={() => onclear?.()}>
		{m.filter_dialog_clear()}
	</Button>
{/snippet}

{#if phone.current}
	<PhoneSheet bind:open {title}>
		{#snippet close()}
			<Button variant="ghost" class={BAR_ACTION} onclick={finish}>{m.facet_done()}</Button>
		{/snippet}
		<div class="min-h-0 flex-1 overflow-y-auto overscroll-contain border-t px-4 pt-3 pb-4">
			<div class="flex flex-col gap-4">
				{@render counted()}
				{@render children()}
			</div>
		</div>
		{#snippet footer()}
			{@render clear()}
		{/snippet}
	</PhoneSheet>
{:else}
	<Dialog.Root bind:open>
		<Dialog.Content size="lg" class="flex flex-col gap-4">
			<Dialog.Header>
				<Dialog.Title>{title}</Dialog.Title>
				{@render counted()}
			</Dialog.Header>
			<div class={cn(LAYER_BODY, '-mx-5 flex flex-1 flex-col gap-5 px-5 pb-1')}>
				{@render children()}
			</div>
			<Dialog.Footer class="sm:justify-between">
				{@render clear()}
				<Button onclick={finish}>{m.facet_done()}</Button>
			</Dialog.Footer>
		</Dialog.Content>
	</Dialog.Root>
{/if}
