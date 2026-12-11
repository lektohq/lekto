<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { formatDate, quoted } from '#lib/i18n.ts';
	import { userName, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { canRestore } from '#lib/permissions.ts';
	import { session } from '#lib/session.svelte.ts';
	import { restoreDocument } from '#lib/trash.ts';

	type Document = components['schemas']['DocumentDetails'];

	// A file that lies in the trash came in again (docs/use/trash.md): the new document waits
	// red, unprocessed, for a person. It names the old one, if the caller reads it, and offers
	// to take the new one in anyway, to restore the old one in its place (its editors), or to
	// discard the new one, which asks first: it is deleted for good, past the trash.
	let {
		documentId,
		title,
		twinId,
		users,
		editable,
		onleave,
		onreplaced
	}: {
		/** The new document, held red. */
		documentId: string;
		/** Its title, which the question before discarding it names. */
		title: string;
		/** The old one in the trash; null where the caller does not read it. */
		twinId: string | null;
		users: readonly UserName[];
		/** The caller edits the new document. */
		editable: boolean;
		/** The new one is discarded: the view goes back. */
		onleave?: () => void;
		/** The old one is back in its place: the view shows it. */
		onreplaced?: (id: string) => void;
	} = $props();

	let twin = $state<Document | null>(null);
	let busy = $state<'take' | 'restore' | 'discard' | null>(null);
	let asking = $state(false);
	// While one runs, the others wait.
	const acting = $derived(busy !== null);

	$effect(() => {
		const id = twinId;
		twin = null;
		if (id === null) return;
		// The caller may not read it (another's space): the card says so without its name.
		api.GET('/api/v1/documents/{id}', { params: { path: { id } } }).then(
			({ data }) => {
				if (id === twinId) twin = data ?? null;
			},
			() => {}
		);
	});

	const restorable = $derived(twin !== null && canRestore(twin, session.user));
	const said = $derived.by(() => {
		if (!twin?.trash) return null;
		const title = quoted(twin.title);
		const date = formatDate(twin.trash.trashed_at);
		return twin.trash.trashed_by
			? m.trash_held_by({ title, date, name: userName(users, twin.trash.trashed_by) })
			: m.trash_held_anonymous({ title, date });
	});

	async function act(which: NonNullable<typeof busy>, action: () => Promise<void>) {
		busy = which;
		try {
			await action();
		} catch (error) {
			reportError(error);
		} finally {
			busy = null;
		}
	}

	const params = () => ({ params: { path: { id: documentId } } });

	const takeIn = () =>
		act('take', async () => {
			await unwrap(api.POST('/api/v1/documents/{id}/accept', params()));
			toast.success(m.trash_taken_in());
		});

	const restoreOld = () =>
		act('restore', async () => {
			if (!twin) return;
			await restoreDocument(twin.id, documentId);
			toast.success(m.trash_restored_one({ title: quoted(twin.title) }));
			onreplaced?.(twin.id);
		});

	// The dialog stays open and reports a failure: it takes what the call throws.
	async function discard() {
		busy = 'discard';
		try {
			await unwrap(api.POST('/api/v1/documents/{id}/discard', params()));
			toast.success(m.trash_discarded());
			onleave?.();
		} finally {
			busy = null;
		}
	}
</script>

<Alert.Root variant="caution" role="status">
	<Alert.Title>{said ? m.trash_held_title() : m.trash_held_unseen()}</Alert.Title>
	<Alert.Description class="flex flex-col items-start gap-3">
		<p>
			{#if said}{said}{/if}
			{m.trash_held_unprocessed()}
		</p>
		{#if editable}
			<div class="flex flex-wrap gap-2">
				<Button
					type="button"
					variant="outline"
					busy={busy === 'take'}
					disabled={acting && busy !== 'take'}
					onclick={takeIn}
				>
					{m.trash_take_in()}
				</Button>
				{#if restorable}
					<Button
						type="button"
						variant="outline"
						busy={busy === 'restore'}
						disabled={acting && busy !== 'restore'}
						onclick={restoreOld}
					>
						{m.trash_restore_old()}
					</Button>
				{/if}
				<Button
					type="button"
					variant="destructive"
					busy={busy === 'discard'}
					disabled={acting && busy !== 'discard'}
					onclick={() => (asking = true)}
				>
					{m.trash_discard()}
				</Button>
			</div>
		{/if}
	</Alert.Description>
</Alert.Root>

<ConfirmDialog
	bind:open={asking}
	title={m.trash_discard_title({ title: quoted(title) })}
	description={m.trash_discard_description()}
	confirmLabel={m.trash_discard()}
	onconfirm={discard}
/>
