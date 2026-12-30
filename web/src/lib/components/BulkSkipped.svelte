<script lang="ts">
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { loader } from '#lib/loader.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { labelled, reasonText } from '#lib/reasons.ts';
	import { session } from '#lib/session.svelte.ts';
	import { skippedDialog, type Skipped } from '#lib/skipped-dialog.svelte.ts';

	// The documents an action on many or a rule's application left as they were, each with why
	// ("Details" of its toast and of the page's bar; `lib/skipped-dialog.svelte.ts`): the first
	// `SHOWN` by title (one the caller no longer reads by its reason alone), the rest counted. The
	// reasons stand at once, and the titles the page knew; the others follow.

	const SHOWN = 50;

	const shown = $derived(skippedDialog.shown);
	const rows = $derived(shown?.skipped.slice(0, SHOWN) ?? []);
	const more = $derived(Math.max(0, (shown?.skipped.length ?? 0) - SHOWN));
	/** The documents the page knew no title of. */
	const unnamed = $derived(
		rows.map((row) => row.document_id).filter((id) => shown?.titles[id] === undefined)
	);

	// Their titles in one request (the list takes up to 100 ids, every lane, the hidden ones on
	// demand); a document it does not bring is gone, in the trash or not readable. An admin sees
	// every user's titles, as the action reached them.
	let found = $state.raw<Record<string, string> | null>(null);
	const asked = loader(
		() =>
			unwrap(
				api.GET('/api/v1/documents', {
					params: {
						query: {
							ids: unnamed,
							hidden: 'any',
							limit: SHOWN,
							all_users: session.isAdmin || undefined
						}
					}
				})
			),
		({ items }) => (found = Object.fromEntries(items.map((item) => [item.id, item.title])))
	);
	$effect(() => {
		if (unnamed.length === 0) return;
		found = null;
		void asked.load();
	});
	const titleOf = (row: Skipped) => shown?.titles[row.document_id] ?? found?.[row.document_id];

	/** Whether the Beam can show the document of `row`: it has a title, and is not gone. */
	const open = (row: Skipped) =>
		titleOf(row) !== undefined && row.reason.code !== 'skip_not_available';
	const close = () => skippedDialog.close();
</script>

<Dialog.Root open={shown !== null} onOpenChange={(open) => !open && close()}>
	<Dialog.Content size="md">
		<Dialog.Header>
			<Dialog.Title>{m.bulk_details_title()}</Dialog.Title>
			<Dialog.Description>
				{m.bulk_skipped({ count: formatNumber(shown?.skipped.length ?? 0) })}
			</Dialog.Description>
		</Dialog.Header>
		{#if unnamed.length > 0 && asked.problem}
			<LoadProblem problem={asked.problem} onretry={asked.load} />
		{/if}
		<ul class="flex max-h-[60vh] flex-col divide-y overflow-y-auto">
			{#each rows as row (row.document_id)}
				{const title = $derived(titleOf(row))}
				<li class="flex flex-col gap-0.5 py-2">
					{#if title !== undefined || found}
						{#if title !== undefined && open(row)}
							<BeamTitle
								{title}
								class="max-w-full self-start"
								onview={() =>
									openBeam(
										rows.filter(open).map((each) => each.document_id),
										row.document_id,
										m.bulk_details_title()
									)}
							/>
						{:else}
							<span class="font-medium text-muted-foreground">
								{title ?? m.bulk_unknown_document()}
							</span>
						{/if}
					{:else if !asked.problem}
						<span class="flex min-h-6 items-center max-sm:min-h-11" aria-hidden="true">
							<Skeleton class="h-4 w-1/2" />
						</span>
					{/if}
					<span class="text-sm text-muted-foreground">
						{reasonText(row.reason, labelled(shown?.lookup ?? null))}
					</span>
				</li>
			{/each}
		</ul>
		{#if more > 0}
			<p class="text-sm text-muted-foreground">
				{m.bulk_details_more({ count: formatNumber(more) })}
			</p>
		{/if}
		<Dialog.Footer>
			<Button onclick={close}>{m.close()}</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
