<script lang="ts">
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { onMount } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { bulkDocuments } from '#lib/bulk.ts';
	import { coalesced } from '#lib/coalesce.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import { events } from '#lib/events.svelte.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { scope } from '#lib/scope.svelte.ts';
	import { TRASH_PATH } from '#lib/trash.ts';

	// The way to the trash from the head of the document list (docs/use/trash.md): an icon
	// with how many documents lie there, as the collapsed filters count theirs; none while it is
	// empty. In the reach of the admin's switch; again when a document goes there, comes back
	// or goes for good.
	let count = $state(0);

	async function load() {
		try {
			const counted = await unwrap(
				api.GET('/api/v1/documents/trash/count', { params: { query: { all_users: scope.query } } })
			);
			count = counted.total;
		} catch {
			// The count is a hint: without it the way there stays.
		}
	}

	$effect(() => {
		void scope.allUsers;
		void events.generation;
		void load();
	});

	onMount(() => {
		const reload = coalesced(() => void load(), 400);
		const stop = events.subscribe((event) => {
			if (
				event.type === 'document.trashed' ||
				event.type === 'document.restored' ||
				event.type === 'document.deleted'
			)
				reload();
		});
		return () => {
			reload.cancel();
			stop();
		};
	});
</script>

<IconButton
	href={TRASH_PATH}
	variant="outline"
	class="relative"
	label={count > 0 ? m.trash_title_count({ documents: bulkDocuments(count) }) : m.trash_title()}
	hint={m.trash_title()}
>
	<Trash2 aria-hidden="true" />
	{#if count > 0}
		<span
			class="absolute -top-1 -right-1 grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs font-semibold text-primary-foreground tabular-nums"
			aria-hidden="true"
		>
			{formatNumber(count)}
		</span>
	{/if}
</IconButton>
