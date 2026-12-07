<script lang="ts">
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.ts';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import { pressOnKey } from '#lib/key-shortcut.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// The footer of a dialog that asks before an action: "Cancel" and the action, both held while
	// the action runs (`busy`), the action also while the choice is not complete (`disabled`).
	let {
		label,
		busy = false,
		disabled = false,
		destructive = true,
		onconfirm
	}: {
		label: string;
		busy?: boolean;
		disabled?: boolean;
		destructive?: boolean;
		onconfirm: (event: Event) => void;
	} = $props();

	// ⌘↵ presses the action (`lib/shortcuts.ts`), its tooltip says so.
	let action = $state<HTMLElement | null>(null);
	const keydown = pressOnKey(SHORTCUTS.dialogSubmit, () => action);
</script>

<svelte:window onkeydown={keydown} />

<AlertDialog.Footer>
	<AlertDialog.Cancel disabled={busy}>{m.cancel()}</AlertDialog.Cancel>
	<ShortcutTip shortcut={SHORTCUTS.dialogSubmit} {label}>
		{#snippet children(props)}
			<AlertDialog.Action
				{...props}
				bind:ref={action}
				disabled={busy || disabled}
				onclick={onconfirm}
				class={cn(destructive && buttonVariants({ variant: 'destructive' }))}
			>
				{label}
			</AlertDialog.Action>
		{/snippet}
	</ShortcutTip>
</AlertDialog.Footer>
