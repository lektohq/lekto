<script lang="ts">
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import type { OpenIdentifier } from '#lib/open-identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';

	// What the documents of an open identifier recommend. `spoken` says the reason to a screen
	// reader inside the badge, where no text beside it does.
	let {
		advice,
		spoken = false
	}: { advice: NonNullable<OpenIdentifier['recommendation']>; spoken?: boolean } = $props();
</script>

<Badge variant={advice.action === 'confirm' ? 'green' : 'muted'}>
	{advice.action === 'confirm' ? m.open_advise_confirm() : m.open_advise_reject()}
	{#if spoken}<span class="sr-only">: {reasonText(advice.reason)}</span>{/if}
</Badge>
