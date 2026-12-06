<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import type { Snippet } from 'svelte';
	import FactsPanel from '#lib/components/document/FactsPanel.svelte';
	import PaneHead from '#lib/components/document/PaneHead.svelte';
	import OriginCard from '#lib/components/document/OriginCard.svelte';
	import RelationsCard from '#lib/components/document/RelationsCard.svelte';
	import {
		factCounts,
		factsSummary,
		type CodeFacts,
		type CodePlace,
		type Facts,
		type Span
	} from '#lib/facts.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import * as Card from '#lib/components/ui/card/index.ts';

	// The facts of the document as a pane of the document tab: what it shows of its contact
	// and its codes, counted in the head, on the inner surface below. Facts and codes wait for
	// the text; where the document came from and what it is related with do not hang on it.
	let {
		facts = null,
		documentId,
		documentTitle = '',
		lookup = null,
		topicId = null,
		admin = false,
		onmark,
		onshowcode,
		onchanged,
		end,
		mail = false
	}: {
		facts?: Facts | null;
		documentId: string;
		/** Names the way back after a relation's document was opened from the Beam. */
		documentTitle?: string;
		lookup?: Lookup | null;
		/** The document's topic: identifiers attached point to it by default. */
		topicId?: string | null;
		/** Admins attach identifiers to contacts. */
		admin?: boolean;
		onmark: (spans: Span[], reveal: boolean, label: string) => void;
		onshowcode: (code: CodeFacts, place: CodePlace) => void;
		/** After an identifier was attached: the facts are read again. */
		onchanged: () => void;
		/** At the end of the head: the pane's switch. */
		end?: Snippet;
		/** A mail brought the document: its origin shows above the relations. */
		mail?: boolean;
	} = $props();

	const summary = $derived(facts ? factsSummary(factCounts(facts)) : '');
</script>

<Card.Root
	as="aside"
	size="flush"
	aria-label={m.facts_title()}
	class="flex min-h-[32rem] min-w-0 flex-1 flex-col overflow-hidden lg:min-h-0"
>
	<!-- The head only where it holds something: on a phone the pane has no switch. -->
	{#if end || summary}
		<PaneHead {end}>
			{#if summary}<span class="px-1 text-sm text-muted-foreground">{summary}</span>{/if}
		</PaneHead>
	{/if}
	<div class="relative min-h-0 flex-1 overflow-y-auto bg-surface p-3.5">
		{#if facts}
			<FactsPanel
				{facts}
				{documentId}
				{lookup}
				{topicId}
				{admin}
				{onmark}
				{onshowcode}
				{onchanged}
			/>
		{:else}
			<p class="p-2 text-sm text-muted-foreground">{m.facts_pending()}</p>
		{/if}
		{#if mail}<div class="mt-3.5"><OriginCard {documentId} /></div>{/if}
		<div class="mt-3.5"><RelationsCard {documentId} {documentTitle} {lookup} /></div>
	</div>
</Card.Root>
