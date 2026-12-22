<script lang="ts" module>
	/** Deleting what a dialog edits. */
	export interface Deleting {
		/** Deletes it, asked first; refused, the question stays with the reason as a toast. */
		ondelete?: () => Promise<void>;
		/** The question, which names the object, and what deleting means. */
		deleteTitle?: string;
		deleteDescription?: string;
		/** The word of deleting, where it is another ("Widerrufen" for an API token). */
		deleteLabel?: string;
	}
</script>

<script lang="ts">
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import type { Snippet } from 'svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { CloseGuard } from '#lib/close-guard.svelte.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';

	// The dialog around a form (`FormDialog`, `EditorShell`) with the questions it asks: before
	// Escape, a click beside it or its X closes it over what was typed
	// (`lib/close-guard.svelte.ts`), and before deleting. `children` hand it what the fields hear
	// (`changed`) and place the button that deletes (`remove`): at the start of the footer, on a
	// phone at the end of the body, there named in full. Once deleted the dialog stays open:
	// `ondelete` closes it.
	let {
		open = $bindable(false),
		held = false,
		dirty,
		ondelete,
		deleteTitle = '',
		deleteDescription = '',
		deleteLabel = m.delete_title(),
		children
	}: {
		open?: boolean;
		/** Its action runs: nothing closes it. */
		held?: boolean;
		/** Whether it holds something unsaved; without it, whether something was typed. */
		dirty?: boolean;
		children: Snippet<[{ changed: (event: Event) => void; remove: Snippet | undefined }]>;
	} & Deleting = $props();

	const guard = new CloseGuard();
	let deleting = $state(false);

	$effect(() => {
		if (open) guard.start();
	});
</script>

{#snippet remove()}
	<Button
		type="button"
		variant={phone.current ? 'outline' : 'ghost'}
		class={phone.current ? 'mt-2 text-destructive' : 'text-destructive hover:text-destructive'}
		aria-label={phone.current ? undefined : deleteTitle}
		onclick={() => (deleting = true)}
	>
		<Trash2 aria-hidden="true" />
		{phone.current ? deleteTitle : deleteLabel}
	</Button>
{/snippet}

<Dialog.Root
	bind:open={() => open, (next) => (next || (!held && guard.wants(dirty))) && (open = next)}
>
	{@render children({ changed: guard.changed, remove: ondelete ? remove : undefined })}
</Dialog.Root>

<!-- Beside the dialog, not in it: a question over it, with a ground of its own. -->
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
		bind:open={deleting}
		title={deleteTitle}
		description={deleteDescription}
		confirmLabel={deleteLabel}
		onconfirm={ondelete}
	/>
{/if}
