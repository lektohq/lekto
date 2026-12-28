<script lang="ts">
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.ts';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { pressOnKey } from '#lib/key-shortcut.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import { m } from '#lib/paraglide/messages.js';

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
	<AlertDialog.Cancel {busy}>{m.cancel()}</AlertDialog.Cancel>
	<ShortcutTip shortcut={SHORTCUTS.dialogSubmit} {label}>
		{#snippet children(props)}
			<AlertDialog.Action
				{...props}
				bind:ref={action}
				variant={destructive ? 'destructive' : 'default'}
				{busy}
				{disabled}
				onclick={onconfirm}
			>
				{label}
			</AlertDialog.Action>
		{/snippet}
	</ShortcutTip>
</AlertDialog.Footer>
