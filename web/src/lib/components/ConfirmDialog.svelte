<script lang="ts">
	import ConfirmFooter from '#lib/components/ConfirmFooter.svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.ts';
	import { reportError } from '#lib/errors.ts';

	// Asks before a destructive action. The action runs on confirm; the dialog closes when it
	// succeeds and stays open (with the error as a toast) when it fails.
	let {
		open = $bindable(false),
		title,
		description,
		detail,
		confirmLabel,
		destructive = true,
		returnTo = null,
		onconfirm
	}: {
		open?: boolean;
		title: string;
		description: string;
		/** A second paragraph below the description, where it says something else. */
		detail?: string;
		confirmLabel: string;
		destructive?: boolean;
		/** Where the focus goes when the dialog closes; by default back to what opened it. */
		returnTo?: HTMLElement | null;
		onconfirm: () => Promise<void>;
	} = $props();

	let busy = $state(false);

	async function confirm(event: Event) {
		event.preventDefault();
		busy = true;
		try {
			await onconfirm();
			open = false;
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}
</script>

<AlertDialog.Root bind:open>
	<AlertDialog.Content
		size="md"
		onCloseAutoFocus={(event) => {
			if (!returnTo?.isConnected) return;
			event.preventDefault();
			returnTo.focus();
		}}
	>
		<AlertDialog.Header>
			<AlertDialog.Title>{title}</AlertDialog.Title>
			{#if detail}
				<AlertDialog.Description class="flex flex-col gap-2">
					<span>{description}</span>
					<span>{detail}</span>
				</AlertDialog.Description>
			{:else}
				<AlertDialog.Description>{description}</AlertDialog.Description>
			{/if}
		</AlertDialog.Header>
		<ConfirmFooter label={confirmLabel} {busy} {destructive} onconfirm={confirm} />
	</AlertDialog.Content>
</AlertDialog.Root>
