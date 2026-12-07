<script lang="ts">
	import { page } from '$app/state';
	import { BASE } from '#lib/base.ts';
	import BackLink from '#lib/components/BackLink.svelte';
	import { gotoWithState } from '#lib/held-state.ts';
	import { isNamedShortcut } from '#lib/key-shortcut.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { returnTo } from '#lib/return-to.svelte.ts';

	// The way back from a document: after a jump (the Beam, a dialog) to the place it came from,
	// one step back in the history (`lib/way-back.ts`); else to the inbox it was opened from, or
	// to the document list as it was left. Esc goes the same way (`lib/shortcuts.ts`), where no
	// field has the focus and nothing lies over the page.
	let { inbox }: { inbox: boolean } = $props();

	const from = $derived(page.state.from ?? null);
	const href = $derived(inbox ? `${BASE}/inbox` : returnTo.documents);

	function keydown(event: KeyboardEvent) {
		if (!isNamedShortcut(event, SHORTCUTS.documentBack.keys[0][0])) return;
		event.preventDefault();
		if (from) history.back();
		else void gotoWithState(href, inbox ? returnTo.inboxState : returnTo.state);
	}
</script>

<svelte:window onkeydown={keydown} />

{#if from}
	<BackLink {href} label={m.back_to({ place: from.label })} back={() => history.back()} />
{:else}
	<BackLink
		{href}
		label={inbox ? m.nav_inbox() : m.nav_documents()}
		state={inbox ? returnTo.inboxState : returnTo.state}
	/>
{/if}
