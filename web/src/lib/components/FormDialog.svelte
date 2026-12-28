<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
	import PhoneEditorBar, { FULL_SCREEN } from '#lib/components/PhoneEditorBar.svelte';
	import type { Snippet } from 'svelte';
	import AsyncForm from '#lib/components/AsyncForm.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { phoneFrame } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import DialogError from '#lib/components/DialogError.svelte';
	import DialogFooter from '#lib/components/DialogFooter.svelte';
	import GuardedDialog, { type Deleting } from '#lib/components/GuardedDialog.svelte';
	import { FormRun } from '#lib/form-run.svelte.ts';

	// A short form in a dialog (a space, a webhook, a code, a token): its title, the fields
	// (`children`, told the error for `aria-invalid`), what the API answered beside the submit
	// button (`DialogError`), and "Cancel" before it. On a phone it fills the screen with the bar of every
	// editor ("Cancel" · title · submit; web/DESIGN.md, "Dialogs"). `action` runs on submit; the dialog is busy meanwhile,
	// closes when it resolves and stays open with the error when it throws. Closing over what was
	// typed by Escape, a click beside it or the X asks first (`GuardedDialog`;
	// `guarded={false}` for a dialog whose text is nothing to lose, a code); "Abbrechen" does not.
	// `ondelete` deletes what the dialog edits, which then closes.
	let {
		open = $bindable(false),
		inEntry,
		title,
		description,
		submitLabel,
		shortSubmitLabel = submitLabel,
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
		/** The history entry holds whether it is open (`GuardedDialog`). */
		inEntry?: boolean;
		title: string;
		description?: string;
		submitLabel: string;
		/** The submit in the phone's bar, a short verb, where `submitLabel` is longer. */
		shortSubmitLabel?: string;
		/** Submitting is not possible yet (a name is missing). */
		disabled?: boolean;
		destructive?: boolean;
		/** The width of the dialog (web/DESIGN.md, "Dialogs"). */
		size?: 'sm' | 'md' | 'lg';
		action: () => Promise<void>;
		/** A second way to finish, at the start of the footer, without asking (an open
		 * identifier: rejecting it beside confirming it); `disabled` while it is not possible
		 * yet, on its own beside `disabled` of submitting. */
		alternative?: { label: string; disabled?: boolean; action: () => Promise<void> };
		/** Ask before Escape, a click beside the dialog or its X drop what was typed. */
		guarded?: boolean;
		/** The fields, told the error and the id of the text that says it, for a field's
		 * `aria-describedby`. */
		children: Snippet<[string | null, string]>;
	} & Omit<Deleting, 'deleteLabel'> = $props();

	// The error, which a field it marks invalid names (`aria-describedby`).
	const uid = $props.id();
	const errorId = `${uid}-error`;

	// One run for both ways to finish: neither starts while the other runs, nothing closes the
	// dialog meanwhile, and the error is that of the last one.
	const run = new FormRun();
	const close = () => void (open = false);
</script>

{#snippet other(busy: boolean)}
	{#if alternative}
		<Button
			type="button"
			variant="outline"
			class={phoneFrame.current ? 'mt-2' : ''}
			disabled={alternative.disabled}
			{busy}
			onclick={() => run.start(alternative.action, close)}
		>
			{alternative.label}
		</Button>
	{/if}
{/snippet}

<GuardedDialog
	bind:open
	{inEntry}
	held={run.busy}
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
			showCloseButton={!phoneFrame.current}
			class={cn('flex flex-col overflow-hidden', phoneFrame.current && FULL_SCREEN)}
		>
			<AsyncForm
				class={cn('flex min-h-0 flex-col gap-4', phoneFrame.current && 'flex-1 gap-0')}
				{action}
				{run}
				onchanged={changed}
				ondone={close}
			>
				{#snippet children({ busy, error })}
					{#if phoneFrame.current}
						<!-- On a phone the editor pattern of web/DESIGN.md: full screen, a bar on top. -->
						<PhoneEditorBar
							{title}
							submitLabel={shortSubmitLabel}
							{destructive}
							{disabled}
							{busy}
							oncancel={close}
						/>
						<DialogError {error} id={errorId} />
					{:else}
						<Dialog.Header>
							<Dialog.Title>{title}</Dialog.Title>
							{#if description}<Dialog.Description>{description}</Dialog.Description>{/if}
						</Dialog.Header>
					{/if}
					<!-- Title and footer stay; the fields scroll, the scrollbar at the dialog's edge. The
					     same element in both frames, with the focus in it: a phone may turn, a keyboard
					     take half the window. -->
					<div
						class={cn(
							'flex min-h-0 flex-col gap-4 overflow-y-auto overscroll-contain',
							phoneFrame.current ? 'flex-1 p-4' : '-mx-5 -my-1 px-5 py-1'
						)}
					>
						{#if phoneFrame.current && description}
							<p class="text-sm text-muted-foreground">{description}</p>
						{/if}
						{@render fields(error, errorId)}
						{#if phoneFrame.current}
							{@render other(busy)}
							{@render remove?.()}
						{/if}
					</div>
					{#if !phoneFrame.current}
						<DialogError {error} id={errorId} />
						<DialogFooter {submitLabel} {destructive} {disabled} {busy} oncancel={close}>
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
