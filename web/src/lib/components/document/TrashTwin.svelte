<script lang="ts">
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { formatDate, quoted } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { userName, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { canRestore } from '#lib/permissions.ts';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { discardDocument, restoreDocument } from '#lib/trash.ts';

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
	/** It cannot be found: the caller does not read it any more. */
	let missing = $state(false);
	let problem = $state<string | null>(null);
	let busy = $state<'take' | 'restore' | 'discard' | null>(null);
	let asking = $state(false);
	// While one runs, the others wait.
	const acting = $derived(busy !== null);

	const begin = latest();
	function load() {
		const id = twinId;
		const current = begin();
		twin = null;
		missing = false;
		problem = null;
		if (id === null) return;
		void unwrap(api.GET('/api/v1/documents/{id}', { params: { path: { id } } })).then(
			(found) => {
				if (current()) twin = found;
			},
			(error) => {
				if (!current()) return;
				if (error instanceof ApiError && error.status === 404) missing = true;
				else problem = describeError(error);
			}
		);
	}
	$effect(() => {
		void twinId;
		untrack(load);
	});

	// It lies in another's space: the card says so without its name.
	const unseen = $derived(twinId === null || missing);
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

	const takeIn = () =>
		act('take', async () => {
			await unwrap(
				api.POST('/api/v1/documents/{id}/accept', { params: { path: { id: documentId } } })
			);
			toast.success(m.trash_taken_in());
		});

	// Who left while an answer was on its way hears of it from a toast only.
	const here = stillHere(() => documentId);

	const restoreOld = () =>
		act('restore', async () => {
			if (!twin) return;
			const [old, still] = [twin, here()];
			await restoreDocument(old.id, documentId);
			toast.success(m.trash_restored_one({ title: quoted(old.title) }), {
				description: m.trash_new_deleted()
			});
			if (still()) onreplaced?.(old.id);
		});

	// The dialog stays open and reports a failure: it takes what the call throws.
	async function discard() {
		const still = here();
		busy = 'discard';
		try {
			await discardDocument(documentId);
			toast.success(m.trash_discarded());
			if (still()) onleave?.();
		} finally {
			busy = null;
		}
	}
</script>

<Alert.Root variant="caution" role="status">
	<Alert.Title>
		{#if unseen}
			{m.trash_held_unseen()}
		{:else if twin && !twin.trash}
			{m.trash_held_back({ title: quoted(twin.title) })}
		{:else}
			{m.trash_held_title()}
		{/if}
	</Alert.Title>
	<Alert.Description class="flex flex-col items-start gap-3">
		{#if problem}
			<LoadProblem {problem} onretry={load} />
		{:else if !unseen && !twin}
			<Loading />
		{/if}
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
