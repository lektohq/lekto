<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import PhoneEditorBar, { FULL_SCREEN } from '#lib/components/PhoneEditorBar.svelte';
	import type { Snippet } from 'svelte';
	import AsyncForm from '#lib/components/AsyncForm.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import { CloseGuard } from '#lib/close-guard.svelte.ts';
	import { describeError } from '#lib/errors.ts';

	// A short form in a dialog (a space, a webhook, a code, a token): its title, the fields
	// (`children`, told the error for `aria-invalid`), what the API answered below them, and
	// "Cancel" before the submit button. On a phone it fills the screen with the bar of every
	// editor ("Cancel" · title · submit; web/DESIGN.md, "Dialogs"). `action` runs on submit; the dialog is busy meanwhile,
	// closes when it resolves and stays open with the error when it throws. Closing over what was
	// typed by Escape, a click beside it or the X asks first (`lib/close-guard.svelte.ts`;
	// `guarded={false}` for a dialog whose text is nothing to lose, a code); "Abbrechen" does not.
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
		deleteTitle = '',
		deleteDescription = '',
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
		/** Deleting what the dialog edits: asked first, in the footer as the editors have it. */
		ondelete?: () => Promise<void>;
		deleteTitle?: string;
		deleteDescription?: string;
		/** A second way to finish, at the start of the footer, without asking (an open
		 * identifier: rejecting it beside confirming it). */
		alternative?: { label: string; action: () => Promise<void> };
		/** Ask before Escape, a click beside the dialog or its X drop what was typed. */
		guarded?: boolean;
		/** The fields, told the error and the id of the text below them that says it, for a field's
		 * `aria-describedby`. */
		children: Snippet<[string | null, string]>;
	} = $props();

	// The error below the fields, which a field it marks invalid names (`aria-describedby`).
	const uid = $props.id();
	const errorId = `${uid}-error`;

	let confirming = $state(false);
	let altBusy = $state(false);
	let altError = $state<string | null>(null);

	const guard = new CloseGuard();
	let saving = $state(false);

	$effect(() => {
		if (open) {
			altError = null;
			guard.start();
		}
	});

	async function runAlternative() {
		if (!alternative || altBusy) return;
		altBusy = true;
		altError = null;
		try {
			await alternative.action();
			open = false;
		} catch (problem) {
			altError = describeError(problem);
		} finally {
			altBusy = false;
		}
	}
</script>

<!-- While the action runs nothing closes the dialog (X, Escape, a click beside it,
"Abbrechen"). -->
<Dialog.Root
	bind:open={
		() => open, (next) => (next || (!saving && (!guarded || guard.wants()))) && (open = next)
	}
>
	<Dialog.Content
		{size}
		showCloseButton={!phone.current}
		class={cn('flex flex-col overflow-hidden', phone.current && FULL_SCREEN)}
	>
		<AsyncForm
			class={cn('flex min-h-0 flex-col gap-4', phone.current && 'flex-1 gap-0')}
			{action}
			bind:busy={saving}
			onchanged={guard.changed}
			ondone={() => (open = false)}
		>
			{#snippet children({ busy, error })}
				{#if phone.current}
					<!-- On a phone the editor pattern of web/DESIGN.md: full screen, a bar on top. -->
					<PhoneEditorBar
						{title}
						{submitLabel}
						{destructive}
						{disabled}
						{busy}
						oncancel={() => (open = false)}
					/>
					<div class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto overscroll-contain p-4">
						{#if description}<p class="text-sm text-muted-foreground">{description}</p>{/if}
						{@render fields(error, errorId)}
						{#if error ?? altError}<Field.Error id={errorId}>{error ?? altError}</Field.Error>{/if}
						{#if alternative}
							<Button
								type="button"
								variant="outline"
								class="mt-2"
								{busy}
								disabled={altBusy}
								onclick={runAlternative}
							>
								{alternative.label}
							</Button>
						{/if}
						{#if ondelete}
							<Button
								type="button"
								variant="outline"
								class="mt-2 text-destructive"
								onclick={() => (confirming = true)}
							>
								<Trash2 aria-hidden="true" />
								{deleteTitle}
							</Button>
						{/if}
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
					{#if error ?? altError}<Field.Error id={errorId}>{error ?? altError}</Field.Error>{/if}
					<Dialog.Footer>
						{#if alternative}
							<Button
								type="button"
								variant="outline"
								class="sm:mr-auto"
								{busy}
								disabled={altBusy}
								onclick={runAlternative}
							>
								{alternative.label}
							</Button>
						{/if}
						{#if ondelete}
							<Button
								type="button"
								variant="ghost"
								class="text-destructive hover:text-destructive sm:mr-auto"
								aria-label={deleteTitle}
								onclick={() => (confirming = true)}
							>
								<Trash2 aria-hidden="true" />
								{m.delete_title()}
							</Button>
						{/if}
						<Button type="button" variant="ghost" {busy} onclick={() => (open = false)}>
							{m.cancel()}
						</Button>
						<ShortcutTip shortcut={SHORTCUTS.dialogSubmit} label={submitLabel}>
							{#snippet children(props)}
								<Button
									{...props}
									type="submit"
									variant={destructive ? 'destructive' : 'default'}
									{busy}
									disabled={altBusy || disabled}
								>
									{submitLabel}
								</Button>
							{/snippet}
						</ShortcutTip>
					</Dialog.Footer>
				{/if}
			{/snippet}
		</AsyncForm>
	</Dialog.Content>
</Dialog.Root>

<ConfirmDialog
	bind:open={guard.asking}
	title={m.unsaved_title()}
	description={m.unsaved_hint()}
	confirmLabel={m.unsaved_discard()}
	onconfirm={async () => {
		open = false;
	}}
/>

{#if ondelete}
	<ConfirmDialog
		bind:open={confirming}
		title={deleteTitle}
		description={deleteDescription}
		confirmLabel={m.delete_title()}
		onconfirm={async () => {
			await ondelete();
			open = false;
		}}
	/>
{/if}
