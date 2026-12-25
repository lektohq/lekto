<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
	import type { Snippet } from 'svelte';
	import AsyncForm from '#lib/components/AsyncForm.svelte';
	import DialogFooter from '#lib/components/DialogFooter.svelte';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { FormRun } from '#lib/form-run.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// "Was die Änderung bewirkt" (web/DESIGN.md, "Change preview"): what a change would do, asked
	// before it takes effect (saving a document's form, applying "PDF bearbeiten"). A centred
	// dialog on a phone too: the description says nothing is stored yet, the body what follows
	// (`children`, scrolling), "Abbrechen" and the action. `action` runs on submit; the dialog is
	// busy meanwhile, closes when it resolves and stays open with the error when it throws.
	let {
		open = $bindable(false),
		description,
		submitLabel,
		destructive = false,
		action,
		children: body
	}: {
		open?: boolean;
		description: string;
		submitLabel: string;
		/** Where the change loses something (a document no part replaces). */
		destructive?: boolean;
		action: () => Promise<void>;
		children: Snippet;
	} = $props();

	const saving = new FormRun();
</script>

<!-- While the action runs nothing closes the dialog. -->
<Dialog.Root bind:open={() => open, (next) => (next || !saving.busy) && (open = next)}>
	<Dialog.Content size="md">
		<AsyncForm
			class="flex min-h-0 flex-col gap-4"
			{action}
			run={saving}
			ondone={() => (open = false)}
		>
			{#snippet children({ busy, error })}
				<Dialog.Header>
					<Dialog.Title>{m.dryrun_title()}</Dialog.Title>
					<Dialog.Description>{description}</Dialog.Description>
				</Dialog.Header>
				<div class="max-h-[60vh] overflow-auto">{@render body()}</div>
				{#if error}<Field.Error>{error}</Field.Error>{/if}
				<DialogFooter {submitLabel} {destructive} {busy} oncancel={() => (open = false)} />
			{/snippet}
		</AsyncForm>
	</Dialog.Content>
</Dialog.Root>
