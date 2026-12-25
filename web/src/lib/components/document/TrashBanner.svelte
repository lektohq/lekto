<script lang="ts">
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { formatDate, quoted } from '#lib/i18n.ts';
	import type { UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { canRestore } from '#lib/permissions.ts';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { restoreDocument, trashReason, type Trash } from '#lib/trash.ts';
	import { toast } from 'svelte-sonner';

	type Document = components['schemas']['DocumentDetails'];

	// A document in the trash, above its view (docs/use/trash.md): since when and why it lies
	// there, when Lekto deletes it for good, and that it is read only until then. Its editors
	// restore it (on the right, the one call to act); admins delete it for good before its
	// time (on the left, asked first).
	let {
		document,
		trash,
		users,
		onrestored,
		onpurged
	}: {
		document: Document;
		trash: Trash;
		users: readonly UserName[];
		/** It is back: the view reads it anew. */
		onrestored: () => void;
		/** It is gone for good: the view goes back. */
		onpurged: () => void;
	} = $props();

	let busy = $state(false);
	let asking = $state(false);

	const restorable = $derived(canRestore(document, session.user));
	const purgeable = $derived(session.isAdmin);
	const text = $derived(
		[
			`${trashReason(trash, users)}.`,
			m.trash_banner_until({ date: formatDate(trash.purge_at) }),
			trash.reason === 'merged'
				? trash.merged_into
					? m.trash_banner_merged({ title: quoted(trash.merged_into.title) })
					: m.trash_banner_merged_unseen()
				: trash.reason === 'split'
					? m.trash_banner_split()
					: null
		]
			.filter(Boolean)
			.join(' ')
	);

	async function restore() {
		busy = true;
		try {
			await restoreDocument(document.id);
			toast.success(m.trash_restored_one({ title: quoted(document.title) }));
			onrestored();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	const here = stillHere(() => document.id);

	async function purge() {
		const still = here();
		await unwrap(
			api.DELETE('/api/v1/documents/trash/{id}', { params: { path: { id: document.id } } })
		);
		toast.success(m.trash_purged_one({ title: quoted(document.title) }));
		if (still()) onpurged();
	}
</script>

<Alert.Root role="status" class="flex flex-wrap items-start gap-x-2.5 gap-y-3">
	<Trash2 class="mt-0.5 shrink-0" aria-hidden="true" />
	<div class="flex min-w-0 flex-1 basis-64 flex-col gap-0.5">
		<Alert.Title>{m.trash_banner_title({ date: formatDate(trash.trashed_at) })}</Alert.Title>
		<Alert.Description>{text}</Alert.Description>
	</div>
	{#if purgeable || restorable}
		<div class="flex flex-wrap gap-2 max-sm:w-full">
			{#if purgeable}
				<Button variant="destructive" size="sm" onclick={() => (asking = true)}>
					{m.trash_purge()}
				</Button>
			{/if}
			{#if restorable}
				<Button size="sm" {busy} onclick={restore}>{m.trash_restore()}</Button>
			{/if}
		</div>
	{/if}
</Alert.Root>

<ConfirmDialog
	bind:open={asking}
	title={m.trash_purge_title()}
	description={m.trash_purge_one({ title: quoted(document.title) })}
	confirmLabel={m.trash_purge()}
	onconfirm={purge}
/>
