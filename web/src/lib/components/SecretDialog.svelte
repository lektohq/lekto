<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import Check from '@lucide/svelte/icons/check';
	import Copy from '@lucide/svelte/icons/copy';
	import type { Snippet } from 'svelte';
	import SecretField from '#lib/components/SecretField.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { writeClipboard } from '#lib/clipboard.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { onChange } from '#lib/watch.svelte.ts';

	// Shows a secret exactly once (API token, webhook secret, recovery codes). The secret lives
	// only in the page's memory: closing the dialog drops it, nothing is stored.
	let {
		secret,
		title,
		description,
		onclose,
		returnTo = null,
		field = null,
		extra,
		action
	}: {
		secret: string | null;
		title: string;
		description: string;
		onclose: () => void;
		/** Where the focus goes when the dialog closes. */
		returnTo?: HTMLElement | null;
		/** The secret as a field with its name, beside others in `extra`; null: on its own. */
		field?: { label: string; hint?: string } | null;
		extra?: Snippet;
		/** What to do with it next, in place of "Ist gesichert" as the main action. */
		action?: Snippet;
	} = $props();

	let copied = $state(false);
	// Another secret (or none, the dialog closed) has not been copied yet.
	onChange(
		() => secret,
		() => (copied = false)
	);

	async function copy() {
		if (!secret) return;
		// Without a clipboard (an insecure page) the text stays selectable.
		copied = await writeClipboard(secret);
	}
</script>

<Dialog.Root bind:open={() => secret !== null, (open) => !open && onclose()}>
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
				<SecretField {...field} value={secret} />
			{:else}
				<pre
					class="rounded-xl border bg-secondary p-3 font-mono text-sm break-all whitespace-pre-wrap select-all"
					data-testid="secret">{secret}</pre>
			{/if}
			{@render extra?.()}
			<Dialog.Footer>
				{#if !field}
					<Button variant="outline" onclick={copy}>
						{#if copied}<Check aria-hidden="true" />{:else}<Copy aria-hidden="true" />{/if}
						{copied ? m.secret_copied() : m.secret_copy()}
					</Button>
				{/if}
				<Button variant={action ? 'outline' : 'default'} onclick={onclose}>
					{m.secret_done()}
				</Button>
				{@render action?.()}
			</Dialog.Footer>
		{/if}
	</Dialog.Content>
</Dialog.Root>
