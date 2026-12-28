<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
	import Check from '@lucide/svelte/icons/check';
	import Copy from '@lucide/svelte/icons/copy';
	import type { Snippet } from 'svelte';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import DialogError from '#lib/components/DialogError.svelte';
	import SecretField from '#lib/components/SecretField.svelte';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { writeClipboard } from '#lib/clipboard.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { onChange } from '#lib/watch.svelte.ts';

	// Shows a secret exactly once (API token, webhook secret, recovery codes). The secret lives
	// only in the page's memory: closing the dialog drops it, nothing is stored. Until it was
	// copied, closing the dialog and leaving the page ask first; "Ist gesichert" does not.
	let {
		secret,
		title,
		description,
		onclose,
		ondone,
		returnTo = null,
		field = null,
		extra,
		action
	}: {
		secret: string | null;
		title: string;
		description: string;
		/** The dialog closes: drop the secret. `leaving`: with the page, so that nothing more is
		 * shown there. */
		onclose: (leaving?: boolean) => void;
		/** After it closed over the page (it was not left meanwhile): what comes next. */
		ondone?: () => void;
		/** Where the focus goes when the dialog closes. */
		returnTo?: HTMLElement | null;
		/** The secret as a field with its name, beside others in `extra`; null: on its own. */
		field?: { label: string; hint?: string } | null;
		extra?: Snippet;
		/** What to do with it next, in place of "Ist gesichert" as the main action. */
		action?: Snippet;
	} = $props();

	let copied = $state(false);
	/** It could not be copied: the dialog says so, and the text stays selectable. */
	let failed = $state(false);
	let guard = $state<UnsavedGuard | null>(null);
	// Another secret (or none, the dialog closed) has not been copied yet.
	onChange(
		() => secret,
		() => (copied = failed = false)
	);

	async function copy() {
		if (!secret) return;
		copied = await writeClipboard(secret);
		failed = !copied;
	}

	function close() {
		onclose();
		ondone?.();
	}
</script>

<Dialog.Root bind:open={() => secret !== null, (open) => !open && guard?.close()}>
	<!-- Shown once: a click beside the dialog does not close it, only "Ist gesichert", the X or
	     Escape do. -->
	<Dialog.Content
		size="md"
		interactOutsideBehavior="ignore"
		onCloseAutoFocus={(event) => {
			if (!returnTo) return;
			event.preventDefault();
			returnTo.focus();
		}}
	>
		<Dialog.Header>
			<Dialog.Title>{title}</Dialog.Title>
			<Dialog.Description>{description}</Dialog.Description>
		</Dialog.Header>
		{#if secret}
			{#if field}
				<SecretField {...field} value={secret} bind:copied />
			{:else}
				<CodeBlock secret data-testid="secret">{secret}</CodeBlock>
			{/if}
			{@render extra?.()}
			<DialogError error={failed ? m.copy_failed() : null} />
			<Dialog.Footer>
				{#if !field}
					<Button variant="outline" onclick={copy}>
						{#if copied}<Check aria-hidden="true" />{:else}<Copy aria-hidden="true" />{/if}
						{copied ? m.secret_copied() : m.secret_copy()}
					</Button>
				{/if}
				<Button variant={action ? 'outline' : 'default'} onclick={close}>
					{m.secret_done()}
				</Button>
				{@render action?.()}
			</Dialog.Footer>
		{/if}
	</Dialog.Content>
</Dialog.Root>
<UnsavedGuard
	bind:this={guard}
	dirty={secret !== null && !copied}
	question={{
		title: m.secret_unsaved_title(),
		hint: m.secret_unsaved_hint(),
		confirm: m.secret_done()
	}}
	onclose={(leaving) => (leaving ? onclose(true) : close())}
/>
