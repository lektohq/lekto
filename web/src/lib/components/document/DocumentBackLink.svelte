<script lang="ts">
	import { PAGES } from '#lib/addresses.ts';
	import BackLink from '#lib/components/BackLink.svelte';
	import { entryState } from '#lib/entry-state.ts';
	import { gotoWithState } from '#lib/held-state.ts';
	import { isNamedShortcut } from '#lib/key-shortcut.ts';
	import { goInHistory } from '#lib/open-layers.svelte.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { returnTo } from '#lib/return-to.svelte.ts';

	// The way back from a document: after a jump (the Beam, a dialog) to the place it came from,
	// one step back in the history (`lib/way-back.ts`); else to the inbox it was opened from, or
	// to the document list as it was left. Esc goes the same way (`lib/shortcuts.ts`), where no
	// field has the focus and nothing lies over the page.
	let { inbox }: { inbox: boolean } = $props();

	const from = $derived(entryState().from ?? null);
	const href = $derived(inbox ? PAGES.inbox : returnTo.documents);

	function keydown(event: KeyboardEvent) {
		if (!isNamedShortcut(event, SHORTCUTS.documentBack)) return;
		event.preventDefault();
		if (from) goInHistory(-1);
		else void gotoWithState(href, inbox ? returnTo.inboxState : returnTo.state);
	}
</script>

<svelte:window onkeydown={keydown} />

{#if from}
	<BackLink {href} label={m.back_to({ place: from.label })} back={() => goInHistory(-1)} />
{:else}
	<BackLink
		{href}
		label={inbox ? m.nav_inbox() : m.nav_documents()}
		state={inbox ? returnTo.inboxState : returnTo.state}
	/>
{/if}
