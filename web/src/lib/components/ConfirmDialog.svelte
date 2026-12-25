<script lang="ts">
	import type { Snippet } from 'svelte';
	import ConfirmFooter from '#lib/components/ConfirmFooter.svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { latest } from '#lib/latest.ts';

	// Asks before a destructive action. The action runs on confirm; the dialog closes when it
	// succeeds and stays open (with the error as a toast) when it fails. Meanwhile nothing the
	// person does closes it (web/DESIGN.md, "Footers"). `children` stands below the description:
	// what the action does in figures.
	let {
		open = $bindable(false),
		title,
		description,
		detail,
		confirmLabel,
		destructive = true,
		returnTo = null,
		onconfirm,
		children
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
		children?: Snippet;
	} = $props();

	let busy = $state(false);

	// Where the place that asks closed the question meanwhile, a later one starts anew, and the
	// answer to this one does not close it.
	const begin = latest();
	$effect.pre(() => {
		if (!open) return;
		begin();
		busy = false;
	});

	async function confirm(event: Event) {
		event.preventDefault();
		const current = begin();
		busy = true;
		try {
			await onconfirm();
			if (current()) open = false;
		} catch (error) {
			reportError(error);
		} finally {
			if (current()) busy = false;
		}
	}
</script>

<AlertDialog.Root bind:open={() => open, (next) => void ((next || !busy) && (open = next))}>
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
		{@render children?.()}
		<ConfirmFooter label={confirmLabel} {busy} {destructive} onconfirm={confirm} />
	</AlertDialog.Content>
</AlertDialog.Root>
