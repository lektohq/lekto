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

	/** The kinds of `<input>` a person types into; not a search, not a tick, a file or a colour. */
	const TYPED = new Set(['text', 'email', 'password', 'url', 'tel', 'number']);
</script>

<script lang="ts">
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import type { Snippet } from 'svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phoneFrame } from '#lib/phone.svelte.ts';

	// The dialog around a form (`FormDialog`, `EditorShell`) with the questions it asks: before
	// Escape, the back button, a click beside it, its X or leaving the page closes it over what was
	// typed (`UnsavedGuard`; "Abbrechen" and saving close it at once), and before deleting.
	// `children` hand it what the fields hear (`changed`) and place the button that deletes
	// (`remove`): at the start of the footer, on a phone at the end of the body, there named in
	// full. Once deleted the dialog stays open: `ondelete` closes it.
	let {
		open = $bindable(false),
		inEntry = false,
		held = false,
		dirty,
		ondelete,
		deleteTitle = '',
		deleteDescription = '',
		deleteLabel = m.delete_title(),
		children
	}: {
		open?: boolean;
		/** The history entry holds whether it is open (`lib/history-state.ts`): leaving the page
		 * leaves it there, and the way back finds it open; the back button leaves its entry,
		 * unless something is unsaved or its action runs. */
		inEntry?: boolean;
		/** Its action runs: nothing closes it, and nothing deletes what it saves. */
		held?: boolean;
		/** Whether it holds something unsaved; without it, whether something was typed. */
		dirty?: boolean;
		children: Snippet<[{ changed: (event: Event) => void; remove: Snippet | undefined }]>;
	} & Deleting = $props();

	/** Whether something was typed into the form since the dialog opened. */
	let touched = $state(false);
	const changes = $derived(open && !held && (dirty ?? touched));
	let unsaved = $state<UnsavedGuard | null>(null);
	let deleting = $state(false);

	$effect(() => {
		if (open) touched = false;
	});
	/** What was typed is stored, and the dialog stays open. */
	export function stored() {
		touched = false;
	}

	/** An `input` event of the form. Typing counts; a search, a tick or a choice does not. */
	function changed(event: Event) {
		const field = event.target;
		if (
			field instanceof HTMLTextAreaElement ||
			(field instanceof HTMLInputElement && TYPED.has(field.type))
		) {
			touched = true;
		}
	}
</script>

{#snippet remove()}
	<Button
		type="button"
		variant={phoneFrame.current ? 'outline' : 'ghost'}
		class={phoneFrame.current
			? 'mt-2 h-auto min-h-11 py-1.5 wrap-anywhere whitespace-normal text-destructive max-sm:h-auto'
			: 'text-destructive hover:text-destructive'}
		aria-label={phoneFrame.current ? undefined : deleteTitle}
		disabled={held}
		onclick={() => (deleting = true)}
	>
		<Trash2 aria-hidden="true" />
		{phoneFrame.current ? deleteTitle : deleteLabel}
	</Button>
{/snippet}

<Dialog.Root
	byEntry={inEntry && !held && !changes}
	bind:open={() => open, (next) => (next ? (open = true) : unsaved?.close())}
>
	{@render children({ changed, remove: ondelete ? remove : undefined })}
</Dialog.Root>

<!-- Beside the dialog, not in it: questions over it, with a ground of their own. -->
<UnsavedGuard
	bind:this={unsaved}
	dirty={changes}
	onclose={(leaving) => {
		if (held) return;
		if (!leaving || !inEntry) open = false;
		deleting = false;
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
