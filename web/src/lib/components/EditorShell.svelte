<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
	/** A tall editor with parts keeps this height whatever part shows (a contact's, an account's). */
	export const TALL = 'h-[min(53.75rem,var(--dialog-max-height))]';
	/** The height of `fixed`. */
	const FIXED = 'h-[min(46.25rem,var(--dialog-max-height))]';
</script>

<script lang="ts">
	import PhoneEditorBar, { FULL_SCREEN } from '#lib/components/PhoneEditorBar.svelte';
	import type { Snippet } from 'svelte';
	import AsyncForm from '#lib/components/AsyncForm.svelte';
	import DialogError from '#lib/components/DialogError.svelte';
	import DialogFooter from '#lib/components/DialogFooter.svelte';
	import GuardedDialog, { type Deleting } from '#lib/components/GuardedDialog.svelte';
	import Segmented, { type Segment } from '#lib/components/Segmented.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { FormRun } from '#lib/form-run.svelte.ts';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone, phoneFrame } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';

	// The frame of a master data editor: a form in a dialog whose body scrolls while its title
	// and its footer (delete, cancel, save) stay; on a phone, in either hand (`phoneFrame`), a sheet
	// over the whole screen with a fixed bar on top ("Cancel" · title · "Save") and deleting at the
	// end of the body. The body stays the same element in both, with the focus in it. Saving
	// runs `action`: the editor is busy meanwhile, closes when it resolves and shows the error
	// beside its button when it throws (`DialogError`). Deleting asks first (`ondelete`, only for an item that
	// exists; it closes the editor itself). A long editor has `tabs` under its
	// title: the caller shows the part of `tab`, the body starts at its top
	// again, and the dialog keeps one height (`class`, `TALL`), on a phone they share its width.
	// Without `action` it saves nothing of its own (the account dialog, whose parts each save
	// themselves): no form around the body, no footer, "Fertig" in the phone's bar. An editor of
	// several steps (web/DESIGN.md, "Dialogs"): the submit of a step before the last leads on
	// (`stay`: it does not close), and a later step has `back`: "Zurück" at the start of the
	// footer, on a phone instead of "Abbrechen" in the bar. An editor whose body is a field of
	// things to work on (the pages of "PDF bearbeiten") keeps its tools in place: `top` stands
	// fixed under the title, `bottom` fixed under the body, and only the body scrolls;
	// `footNote` says at the start of the footer how it is worked (the keyboard). Closing over
	// what was typed by Escape, a click beside it or the X asks first
	// (`GuardedDialog`); "Abbrechen" does not. An editor whose parts save themselves
	// says itself whether one of them holds something unsaved (`dirty`).
	let {
		open = $bindable(false),
		title,
		shortTitle = title,
		description,
		submitLabel = '',
		disabled = false,
		action,
		ondelete,
		deleteTitle,
		deleteDescription,
		deleteLabel,
		class: className,
		size = 'lg',
		fixed = false,
		tabs,
		tab = $bindable(''),
		stay = false,
		back,
		shortSubmitLabel,
		top,
		bottom,
		footNote,
		dirty,
		headAction,
		children: body
	}: {
		open?: boolean;
		title: string;
		/** The title in the phone's bar: what is edited ("Contact"), not its name. */
		shortTitle?: string;
		description?: string;
		submitLabel?: string;
		/** Saving is not possible yet (a name is missing). */
		disabled?: boolean;
		action?: () => Promise<void>;
		/** The height of the dialog with tabs. */
		class?: string;
		/** One height whatever part shows (web/DESIGN.md, "Dialogs": a dialog with parts keeps one height). */
		fixed?: boolean;
		/** The width of the dialog (`Dialog.Content`). */
		size?: 'md' | 'lg' | 'xl';
		tabs?: readonly Segment[];
		tab?: string;
		/** The submit leads to the next step: the editor stays open. */
		stay?: boolean;
		/** Back to the step before ("Zurück"). */
		back?: () => void;
		/** The submit in the phone's bar, a short verb, where `submitLabel` is longer ("Weiter"). */
		shortSubmitLabel?: string;
		/** Fixed under the title: tools, the parts of a selection. */
		top?: Snippet;
		/** Fixed under the body (a phone's selection bar). */
		bottom?: Snippet;
		/** At the start of the desktop footer, muted: how the body is worked. */
		footNote?: string;
		/** Whether the editor holds something unsaved; without it, whether something was typed. */
		dirty?: boolean;
		/** An icon button of the whole thing in the head, far from deleting ("Exportieren"): on a
		 * desktop before the X, on a phone beside the tabs. */
		headAction?: Snippet;
		children: Snippet;
	} & Deleting = $props();

	let content = $state<HTMLElement | null>(null);
	let guarded = $state<GuardedDialog | null>(null);

	/** What was typed is stored, and the editor stays open: closing it asks nothing. */
	export function stored() {
		guarded?.stored();
	}

	let staying = false;
	let scroller = $state<HTMLElement | null>(null);
	const saving = new FormRun();
	const close = () => void (open = false);
	// The browser's back button leads to the step before, as "Zurück" does, and from the first out
	// of the editor.
	closesOnBack(
		() => open && back !== undefined,
		() => saving.busy || back?.()
	);

	$effect(() => {
		void tab;
		if (scroller) scroller.scrollTop = 0;
	});
</script>

{#snippet frame(busy: boolean, error: string | null, remove: Snippet | undefined)}
	{#if phoneFrame.current}
		<PhoneEditorBar
			title={shortTitle}
			submitLabel={action ? (shortSubmitLabel ?? submitLabel) : undefined}
			{disabled}
			{busy}
			cancelLabel={back ? m.editor_back() : undefined}
			oncancel={back ?? close}
		/>
	{:else}
		<Dialog.Header class="shrink-0 px-4 pt-4 pr-12 pb-3">
			{#if headAction}
				<div class="flex items-start gap-2">
					<Dialog.Title class="min-w-0 flex-1">{title}</Dialog.Title>
					<div class="-my-1.5 shrink-0">{@render headAction()}</div>
				</div>
			{:else}
				<Dialog.Title>{title}</Dialog.Title>
			{/if}
			{#if description}<Dialog.Description>{description}</Dialog.Description>{/if}
		</Dialog.Header>
	{/if}
	{#if tabs}
		<div
			class={cn(
				'shrink-0 px-4 pb-3',
				phoneFrame.current && 'pt-3',
				phoneFrame.current && headAction && 'flex items-center justify-between gap-2'
			)}
		>
			<Segmented
				bind:value={tab}
				options={tabs}
				label={title}
				equal={phone.current}
				class={phone.current ? (headAction ? 'min-w-0 flex-1' : 'w-full') : ''}
			/>
			{#if phoneFrame.current && headAction}{@render headAction()}{/if}
		</div>
	{:else if phoneFrame.current && headAction}
		<div class="flex shrink-0 justify-end px-4 pt-2">{@render headAction()}</div>
	{/if}
	{#if phoneFrame.current}<DialogError {error} />{/if}
	{#if top}
		<div
			class={cn(
				'flex shrink-0 flex-col gap-3 border-b bg-card px-4 pb-3',
				phoneFrame.current && 'pt-3'
			)}
		>
			{@render top()}
		</div>
	{/if}
	<div
		bind:this={scroller}
		class={cn(
			'flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto overscroll-contain px-4 pb-4',
			((phoneFrame.current && !tabs) || top) && 'pt-4',
			top && 'bg-background'
		)}
	>
		{#if phoneFrame.current && description}
			<p class="text-sm text-muted-foreground">{description}</p>
		{/if}
		{@render body()}
		{#if phoneFrame.current}{@render remove?.()}{/if}
	</div>
	{#if bottom}
		<div class="shrink-0">{@render bottom()}</div>
	{/if}
	{#if !phoneFrame.current && (action || ondelete)}
		<DialogError {error} class="border-t bg-destructive/5 px-4 py-2" />
		<!-- Without an action of its own but with deleting (an API token, which nobody changes):
		     deleting at the start, "Fertig" at the end (web/DESIGN.md, "Dialogs"). -->
		<DialogFooter
			class="mx-0 mb-0 shrink-0 flex-wrap items-center rounded-none p-4"
			submitLabel={action && submitLabel}
			{disabled}
			{busy}
			oncancel={close}
		>
			{#snippet start()}
				{#if back}
					<Button type="button" variant="ghost" {busy} onclick={back}>
						{m.editor_back()}
					</Button>
				{/if}
				{#if footNote}
					<p class="min-w-0 flex-1 text-meta text-muted-foreground">{footNote}</p>
				{/if}
				{@render remove?.()}
			{/snippet}
		</DialogFooter>
	{/if}
{/snippet}

<GuardedDialog
	bind:this={guarded}
	bind:open
	held={saving.busy}
	{dirty}
	{ondelete}
	{deleteTitle}
	{deleteDescription}
	{deleteLabel}
>
	{#snippet children({ changed, remove })}
		<!-- Without a form of its own the dialog takes the focus as it opens, as a sheet does. -->
		<Dialog.Content
			bind:ref={content}
			{size}
			showCloseButton={!phoneFrame.current}
			tabindex={-1}
			onOpenAutoFocus={(event) => {
				if (action) return;
				event.preventDefault();
				content?.focus();
			}}
			class={cn(
				'flex flex-col gap-0 overflow-hidden p-0',
				phoneFrame.current ? FULL_SCREEN : cn(fixed && FIXED, className)
			)}
		>
			{#if action}
				<AsyncForm
					class="flex min-h-0 flex-1 flex-col"
					run={saving}
					onchanged={changed}
					action={async () => {
						// As it was when the step was submitted.
						staying = stay;
						await action?.();
					}}
					ondone={() => {
						if (!staying) close();
					}}
				>
					{#snippet children({ busy, error })}{@render frame(busy, error, remove)}{/snippet}
				</AsyncForm>
			{:else}
				<div class="flex min-h-0 flex-1 flex-col">{@render frame(false, null, remove)}</div>
			{/if}
		</Dialog.Content>
	{/snippet}
</GuardedDialog>
