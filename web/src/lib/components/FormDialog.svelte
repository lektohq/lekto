<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import PhoneEditorBar, { FULL_SCREEN } from '#lib/components/PhoneEditorBar.svelte';
	import type { Snippet } from 'svelte';
	import AsyncForm from '#lib/components/AsyncForm.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import DialogFooter from '#lib/components/DialogFooter.svelte';
	import GuardedDialog, { type Deleting } from '#lib/components/GuardedDialog.svelte';
	import { FormRun } from '#lib/form-run.svelte.ts';

	// A short form in a dialog (a space, a webhook, a code, a token): its title, the fields
	// (`children`, told the error for `aria-invalid`), what the API answered below them, and
	// "Cancel" before the submit button. On a phone it fills the screen with the bar of every
	// editor ("Cancel" · title · submit; web/DESIGN.md, "Dialogs"). `action` runs on submit; the dialog is busy meanwhile,
	// closes when it resolves and stays open with the error when it throws. Closing over what was
	// typed by Escape, a click beside it or the X asks first (`GuardedDialog`;
	// `guarded={false}` for a dialog whose text is nothing to lose, a code); "Abbrechen" does not.
	// `ondelete` deletes what the dialog edits, which then closes.
	let {
		open = $bindable(false),
		title,
		description,
		submitLabel,
		disabled = false,
		destructive = false,
		size = 'md',
		action,
		ondelete,
		deleteTitle,
		deleteDescription,
		alternative,
		guarded = true,
		children: fields
	}: {
		open?: boolean;
		title: string;
		description?: string;
		submitLabel: string;
		/** Submitting is not possible yet (a name is missing). */
		disabled?: boolean;
		destructive?: boolean;
		/** The width of the dialog (web/DESIGN.md, "Dialogs"). */
		size?: 'sm' | 'md' | 'lg';
		action: () => Promise<void>;
		/** A second way to finish, at the start of the footer, without asking (an open
		 * identifier: rejecting it beside confirming it). */
		alternative?: { label: string; action: () => Promise<void> };
		/** Ask before Escape, a click beside the dialog or its X drop what was typed. */
		guarded?: boolean;
		/** The fields, told the error and the id of the text below them that says it, for a field's
		 * `aria-describedby`. */
		children: Snippet<[string | null, string]>;
	} & Omit<Deleting, 'deleteLabel'> = $props();

	// The error below the fields, which a field it marks invalid names (`aria-describedby`).
	const uid = $props.id();
	const errorId = `${uid}-error`;

	const saving = new FormRun();
	const second = new FormRun();
	const close = () => void (open = false);

	$effect(() => {
		if (open) second.clear();
	});
</script>

{#snippet other(busy: boolean)}
	{#if alternative}
		<Button
			type="button"
			variant="outline"
			class={phone.current ? 'mt-2' : ''}
			{busy}
			disabled={second.busy}
			onclick={() => second.start(alternative.action, close)}
		>
			{alternative.label}
		</Button>
	{/if}
{/snippet}

<GuardedDialog
	bind:open
	held={saving.busy}
	dirty={guarded ? undefined : false}
	ondelete={ondelete &&
		(async () => {
			await ondelete();
			close();
		})}
	{deleteTitle}
	{deleteDescription}
>
	{#snippet children({ changed, remove })}
		<Dialog.Content
			{size}
			showCloseButton={!phone.current}
			class={cn('flex flex-col overflow-hidden', phone.current && FULL_SCREEN)}
		>
			<AsyncForm
				class={cn('flex min-h-0 flex-col gap-4', phone.current && 'flex-1 gap-0')}
				{action}
				run={saving}
				onchanged={changed}
				ondone={close}
			>
				{#snippet children({ busy, error })}
					{@const said = error ?? second.error}
					{#if phone.current}
						<!-- On a phone the editor pattern of web/DESIGN.md: full screen, a bar on top. -->
						<PhoneEditorBar
							{title}
							{submitLabel}
							{destructive}
							{disabled}
							{busy}
							oncancel={close}
						/>
						<div class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto overscroll-contain p-4">
							{#if description}<p class="text-sm text-muted-foreground">{description}</p>{/if}
							{@render fields(error, errorId)}
							{#if said}<Field.Error id={errorId}>{said}</Field.Error>{/if}
							{@render other(busy)}
							{@render remove?.()}
						</div>
					{:else}
						<Dialog.Header>
							<Dialog.Title>{title}</Dialog.Title>
							{#if description}<Dialog.Description>{description}</Dialog.Description>{/if}
						</Dialog.Header>
						<!-- Title and footer stay; the fields scroll, the scrollbar at the dialog's edge. -->
						<div
							class="-mx-5 -my-1 flex min-h-0 flex-col gap-4 overflow-y-auto overscroll-contain px-5 py-1"
						>
							{@render fields(error, errorId)}
						</div>
						{#if said}<Field.Error id={errorId}>{said}</Field.Error>{/if}
						<DialogFooter
							{submitLabel}
							{destructive}
							disabled={second.busy || disabled}
							{busy}
							oncancel={close}
						>
							{#snippet start()}
								{@render other(busy)}
								{@render remove?.()}
							{/snippet}
						</DialogFooter>
					{/if}
				{/snippet}
			</AsyncForm>
		</Dialog.Content>
	{/snippet}
</GuardedDialog>
