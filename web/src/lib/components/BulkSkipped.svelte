<script lang="ts">
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { loader } from '#lib/loader.svelte.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { labelled, reasonText } from '#lib/reasons.ts';
	import { session } from '#lib/session.svelte.ts';

	type Skipped = components['schemas']['SkippedOut'];

	// The documents an action on many or a rule's application left as they were, each with why
	// ("Details" of its toast): the first `SHOWN` by title (one the caller no longer reads by its
	// reason alone), the rest counted. The reasons stand at once, the titles follow.
	let {
		operation,
		lookup,
		titles: known = null,
		onclose
	}: {
		operation: { skipped: Skipped[] } | null;
		/** Names the fields a reason speaks of. */
		lookup: Lookup | null;
		/** The titles by id, where the page knows them (`GET /documents` names none in the
		 * trash); without them the dialog asks. */
		titles?: Readonly<Record<string, string>> | null;
		onclose: () => void;
	} = $props();

	const SHOWN = 50;

	const rows = $derived(operation?.skipped.slice(0, SHOWN) ?? []);
	const more = $derived(Math.max(0, (operation?.skipped.length ?? 0) - SHOWN));

	// The titles of the rows in one request (the list takes up to 100 ids, every lane, the hidden
	// ones on demand); a document it does not bring is gone or not readable. An admin sees every
	// user's titles, as the action reached them.
	let found = $state.raw<Record<string, string> | null>(null);
	const asked = loader(
		() =>
			unwrap(
				api.GET('/api/v1/documents', {
					params: {
						query: {
							ids: rows.map((row) => row.document_id),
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
		if (known || rows.length === 0) return;
		found = null;
		void asked.load();
	});
	/** Null until they are known. */
	const titles = $derived(known ?? found);

	/** Whether the Beam can show the document of `row`: it has a title, and is not gone. */
	const open = (row: Skipped) =>
		titles?.[row.document_id] !== undefined && row.reason.code !== 'skip_not_available';
</script>

<Dialog.Root open={operation !== null} onOpenChange={(open) => !open && onclose()}>
	<Dialog.Content size="md">
		<Dialog.Header>
			<Dialog.Title>{m.bulk_details_title()}</Dialog.Title>
			<Dialog.Description>
				{m.bulk_skipped({ count: formatNumber(operation?.skipped.length ?? 0) })}
			</Dialog.Description>
		</Dialog.Header>
		{#if !titles && asked.problem}
			<LoadProblem problem={asked.problem} onretry={asked.load} />
		{/if}
		<ul class="flex max-h-[60vh] flex-col divide-y overflow-y-auto">
			{#each rows as row (row.document_id)}
				<li class="flex flex-col gap-0.5 py-2">
					{#if titles}
						{@const title = titles[row.document_id]}
						{#if open(row)}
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
						{reasonText(row.reason, labelled(lookup))}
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
			<Button onclick={onclose}>{m.close()}</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
