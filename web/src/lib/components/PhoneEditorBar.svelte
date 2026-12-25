<script lang="ts" module>
	/** A dialog on a phone, in either hand, the editor pattern (web/DESIGN.md, "Dialogs, sheets,
	 * editors"): the whole screen, the safe areas kept free. */
	export const FULL_SCREEN =
		'top-0 left-0 h-dvh max-h-dvh w-full max-w-none translate-x-0 translate-y-0 gap-0 rounded-none border-0 bg-background p-0 pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] sm:top-0 sm:max-h-dvh sm:max-w-none';
	/** A button of a phone's bar: plain words in the brand colour ("Fertig" of a picker too). */
	export const BAR_ACTION = 'px-3 text-base font-semibold text-brand';
</script>

<script lang="ts">
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// The bar on top of an editor on a phone: "Abbrechen", the title, the submit of the form it
	// stands in (in red where it deletes or ends something). Without `submitLabel` the editor
	// saves nothing of its own (its parts do): the title and "Fertig", which closes it. A later
	// step of an editor of several says "Zurück" instead of "Abbrechen" (`cancelLabel`). It
	// stands inside `Dialog.Content`.
	let {
		title,
		submitLabel,
		disabled = false,
		busy = false,
		destructive = false,
		cancelLabel,
		oncancel
	}: {
		title: string;
		submitLabel?: string;
		disabled?: boolean;
		/** The submit runs: it and "Abbrechen" are held, and keep the focus. */
		busy?: boolean;
		destructive?: boolean;
		/** Instead of "Abbrechen": "Zurück" in a later step. */
		cancelLabel?: string;
		oncancel: () => void;
	} = $props();
</script>

<div class="grid h-14 shrink-0 grid-cols-[1fr_auto_1fr] items-center gap-1 border-b bg-card px-1">
	{#if submitLabel === undefined}
		<span></span>
	{:else}
		<Button
			type="button"
			variant="ghost"
			class={cn(BAR_ACTION, 'justify-self-start font-normal')}
			{busy}
			onclick={oncancel}
		>
			{cancelLabel ?? m.cancel()}
		</Button>
	{/if}
	<Dialog.Title class="max-w-[50vw] truncate text-base font-semibold">{title}</Dialog.Title>
	{#if submitLabel === undefined}
		<Button
			type="button"
			variant="ghost"
			class={cn(BAR_ACTION, 'justify-self-end')}
			onclick={oncancel}
		>
			{m.picker_done()}
		</Button>
	{:else}
		<Button
			type="submit"
			variant="ghost"
			class={cn(BAR_ACTION, 'justify-self-end', destructive && 'text-destructive')}
			{disabled}
			{busy}
		>
			{submitLabel}
		</Button>
	{/if}
</div>
