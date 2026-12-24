<script lang="ts">
	import OfferIcon from '#lib/components/OfferIcon.svelte';
	import { m } from '#lib/paraglide/messages.js';

	// What a picker offers for a search that finds no tag of its kind named so: to who may create
	// one "„…“ anlegen …", the tag dialog with the name filled in; to who may not (`proposes`)
	// "„…“ vorschlagen …" with `Send`, the dialog that proposes it.
	let {
		name,
		onclick,
		proposes = false
	}: { name: string; onclick: () => void; proposes?: boolean } = $props();
</script>

<button
	type="button"
	class="flex min-h-12 w-full shrink-0 items-center gap-2.5 rounded-2xl bg-panel px-3.5 text-left font-medium text-brand hover:bg-brand/10"
	{onclick}
>
	<OfferIcon {proposes} />
	<span class="min-w-0 break-words">
		{proposes ? m.propose_named({ name }) : m.create_named({ name })}
	</span>
</button>
