<script lang="ts">
	import type { Snippet } from 'svelte';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { SHORTCUTS } from '#lib/shortcuts.ts';

	// The footer of a dialog with a form (web/DESIGN.md, "Footers"): "Abbrechen" and the submit
	// at its end, both held while the action runs (`busy`); at its start what stands apart from
	// them (`start`: deleting, "Zurück", a second way out). Without `submitLabel` the dialog saves
	// nothing of its own: "Fertig" closes it, as in `PhoneEditorBar`, which carries the two on a
	// phone. It stands inside the form.
	let {
		submitLabel,
		disabled = false,
		busy = false,
		destructive = false,
		oncancel,
		start,
		class: className
	}: {
		submitLabel?: string;
		/** Submitting is not possible yet; "Abbrechen" is. */
		disabled?: boolean;
		busy?: boolean;
		destructive?: boolean;
		oncancel: () => void;
		start?: Snippet;
		class?: string;
	} = $props();
</script>

<Dialog.Footer class={className}>
	{@render start?.()}
	<div class="flex flex-col-reverse gap-2 sm:ml-auto sm:flex-row">
		{#if submitLabel === undefined}
			<Button type="button" onclick={oncancel}>{m.picker_done()}</Button>
		{:else}
			<Button type="button" variant="ghost" {busy} onclick={oncancel}>{m.cancel()}</Button>
			<ShortcutTip shortcut={SHORTCUTS.dialogSubmit} label={submitLabel}>
				{#snippet children(props)}
					<Button
						{...props}
						type="submit"
						variant={destructive ? 'destructive' : 'default'}
						{busy}
						{disabled}
					>
						{submitLabel}
					</Button>
				{/snippet}
			</ShortcutTip>
		{/if}
	</div>
</Dialog.Footer>
