<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import IdCard from '@lucide/svelte/icons/id-card';
	import { masterDataHref } from '#lib/addresses.ts';
	import Figure from '#lib/components/overview/Figure.svelte';
	import Tile from '#lib/components/overview/Tile.svelte';
	import type { OpenCounts } from '#lib/open-identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';

	// The suggestions among the open identifiers on the overview (admins): a domain that
	// fits its contact's name, an IBAN for a profile; shown also with none, like the inbox. The
	// learned ones only the tab of master data lists. The page asks for the counts.
	let {
		counts,
		problem,
		onretry
	}: { counts: OpenCounts | null; problem: string | null; onretry: () => void } = $props();
</script>

<Tile
	title={m.master_identifiers()}
	icon={IdCard}
	href={masterDataHref('identifiers')}
	go={m.overview_identifiers_go()}
	{problem}
	loading={!counts}
	{onretry}
>
	{#if counts}
		<Figure count={counts.suggested} label={m.overview_identifiers_suggestions()} />
	{/if}
</Tile>
