<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { PAGES } from '#lib/addresses.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { isShortcut, isShown } from '#lib/key-shortcut.ts';
	import { openLens } from '#lib/open-lens.svelte.ts';
	import { showPageSearch } from '#lib/page-search.ts';
	import { warmSearch } from '#lib/meaning-search.ts';
	import { entryWords, gotoSearching } from '#lib/words.ts';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import { keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import SearchField from '#lib/components/SearchField.svelte';

	// The search field of the header: Enter searches the documents with the words (and, in the
	// document view, the filters already set, and its lens, which it names); `/` jumps here
	// where it would do nothing else (`isShortcut`: not while one types, not in a dialog). On a
	// desktop the document view has no field of its own: this is it. Where the header shows a
	// magnifier instead of the field (a phone, the widths at which the menu takes the room), `/`
	// goes the magnifier's way: the field of the documents page, or that page with its field in
	// focus (web/DESIGN.md, "Sticky heads").
	let { class: className = '' }: { class?: string } = $props();

	let input = $state<HTMLInputElement | null>(null);
	const DOCUMENTS = PAGES.documents;
	const inDocuments = $derived(page.url.pathname === DOCUMENTS);
	// In the document view the field shows what is searched for, until the user types: the
	// words of the history entry, or those of the lens a plain link opened (`lib/words.ts`).
	let text = $derived(inDocuments ? (entryWords() ?? openLens.query ?? '') : '');

	function submit(event: SubmitEvent) {
		event.preventDefault();
		// Built and read at once, nothing reacts to it.
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		const params = new URLSearchParams(inDocuments ? page.url.search : '');
		params.delete('sort'); // a search sorts as the last search did
		params.delete('page'); // and shows its first page
		if (text.trim()) params.delete('ids'); // words search every document: a selection ends
		const query = params.toString();
		// The words go into the history entry, never into the address.
		void gotoSearching(query ? `${DOCUMENTS}?${query}` : DOCUMENTS, text.trim());
	}

	function keydown(event: KeyboardEvent) {
		if (!isShortcut(event, SHORTCUTS.search, input)) return;
		event.preventDefault();
		if (isShown(input)) input?.focus();
		else if (!showPageSearch()) void goto(`${DOCUMENTS}#search`);
	}
</script>

<svelte:window onkeydown={keydown} />

<form role="search" onsubmit={submit} class={className} novalidate>
	<SearchField
		bind:ref={input}
		class="flex-1"
		bind:value={text}
		label={m.header_search_label()}
		aria-keyshortcuts={keyshortcuts(SHORTCUTS.search)}
		placeholder={inDocuments && openLens.name
			? m.header_search_in({ name: openLens.name })
			: m.header_search_placeholder()}
		oninput={() => warmSearch()}
	>
		{#snippet end()}
			<ShortcutKeys shortcut={SHORTCUTS.search} />
		{/snippet}
	</SearchField>
</form>
