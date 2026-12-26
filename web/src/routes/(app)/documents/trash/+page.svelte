<script lang="ts">
	// Why it is built so: `.knowledge/plans/trash.md`.
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import X from '@lucide/svelte/icons/x';
	import { onMount, type Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { PAGES, documentHref } from '#lib/addresses.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { bulkDocuments } from '#lib/bulk.ts';
	import { BulkRun } from '#lib/bulk.svelte.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import { Chosen } from '#lib/chosen.svelte.ts';
	import BulkHint from '#lib/components/BulkHint.svelte';
	import BulkSkipped from '#lib/components/BulkSkipped.svelte';
	import DocumentLink from '#lib/components/DocumentLink.svelte';
	import { coalesced, LIST_PAUSE_MS } from '#lib/coalesce.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import SelectionMode from '#lib/components/SelectionMode.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import SelectionChooser from '#lib/components/SelectionChooser.svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { formatDate, formatMoment, formatNumber, quoted } from '#lib/i18n.ts';
	import { PageLookup } from '#lib/lookup.svelte.ts';
	import { spaceLabel } from '#lib/masterdata.svelte.ts';
	import { PagedList } from '#lib/paging.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { canRestore } from '#lib/permissions.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { scope } from '#lib/scope.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { keptFor, leftUntil, restoreDocument, trashReason } from '#lib/trash.ts';
	import { cn } from '#lib/utils.ts';
	import { onChange } from '#lib/watch.svelte.ts';

	type Document = components['schemas']['DocumentDetails'];

	// The trash (docs/use/trash.md): the documents the caller reads that lie there, the latest
	// put there first, page by page ("Mehr laden"); for admins every user's with the switch of
	// the reach. Each says where it lay, why it lies there, since when and when Lekto deletes it
	// for good; its title shows it in the Beam, whose "Dokument öffnen" opens it, read only, with
	// the way back here. Its editors restore it from its row ("Wiederherstellen"); "Auswählen"
	// turns on the selection mode, whose bar restores the chosen ones (on the right, the primary
	// action; of them the editors', the API skips the others) and, for admins, deletes them for
	// good after asking (on the left). A reader is offered neither: no selection mode without an
	// action. On a desktop a table, on a phone rows.
	const list = new PagedList<Document>(async (cursor) => {
		const page = await unwrap(
			api.GET('/api/v1/documents/trash', {
				params: {
					query: {
						cursor: (cursor as string | null) ?? undefined,
						all_users: scope.query
					}
				}
			})
		);
		return { items: page.items, next: page.next_cursor };
	});
	const lookup = new PageLookup(reportError);
	const uid = $props.id();
	let total = $state<number | null>(null);
	let selectionMode = $state(false);
	const chosen = new Chosen();
	let restoring = $state<string | null>(null);
	let asking = $state(false);
	const run = new BulkRun((taken) => {
		// What was chosen while the action ran stays.
		if (taken) chosen.drop(taken);
		void refresh();
	});

	const users = $derived(lookup.value?.users ?? []);
	const admin = $derived(session.isAdmin);
	const selection = $derived([...chosen]);
	const restorable = (document: Document) => canRestore(document, session.user);
	// Something to do with a selection: admins delete for good, editors restore.
	const restorableAny = $derived(list.items.some(restorable));
	const selectable = $derived(admin || restorableAny);
	const busy = $derived(run.busy);
	// The mode ends by itself where nothing is left to do (the list changed), but not while an
	// action runs or the bar names what the last one skipped.
	const selecting = $derived(selectionMode && (selectable || busy || run.last !== null));
	// A restore of the chosen ones does something where at least one of them may be restored.
	const restorableChosen = $derived(
		list.items.some((item) => chosen.has(item.id) && restorable(item))
	);
	// How long the trash keeps a document, as one of them shows it (`LEKTO_TRASH_DAYS`).
	const kept = $derived(list.items[0]?.trash ? keptFor(list.items[0].trash) : null);
	const subtitle = $derived(
		total !== null && total > 0 && kept
			? m.trash_subline({ documents: bulkDocuments(total), kept })
			: undefined
	);

	async function count() {
		try {
			const counted = await unwrap(
				api.GET('/api/v1/documents/trash/count', {
					params: { query: { all_users: scope.query } }
				})
			);
			total = counted.total;
		} catch (error) {
			reportError(error);
		}
	}

	async function refresh() {
		await Promise.all([list.refresh(), count()]);
		chosen.keep(list.items.map((item) => item.id));
	}

	$effect(() => {
		void scope.allUsers;
		void events.generation;
		chosen.clear();
		void list.reload();
		void count();
	});

	onChange(
		() => scope.allUsers,
		() => void lookup.load()
	);

	onMount(() => {
		void lookup.load();
		// A document put there, back or gone for good, here or elsewhere.
		const reload = coalesced(() => void refresh(), LIST_PAUSE_MS);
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
			run.stop();
		};
	});

	// In the selection mode a click anywhere in a row (of the table, or of the list on a phone)
	// chooses it or lets it go; the box and its label (the title with the lines below) turn it
	// themselves.
	function chooseRow(event: MouseEvent, id: string) {
		if (event.target instanceof Element && event.target.closest('label, input')) return;
		chosen.turn(id, !chosen.has(id));
	}

	function endSelecting() {
		selectionMode = false;
		chosen.clear();
	}

	/** Every document shown chosen: the pages loaded so far. */
	function choosePage() {
		chosen.addAll(list.items.map((item) => item.id));
	}

	async function restore(document: Document) {
		restoring = document.id;
		try {
			await restoreDocument(document.id);
			toast.success(m.trash_restored_one({ title: quoted(document.title) }));
			await refresh();
		} catch (error) {
			reportError(error);
		} finally {
			restoring = null;
		}
	}

	async function restoreChosen() {
		try {
			await run.start({ ids: selection, query: {} }, { kind: 'restore' });
		} catch (error) {
			reportError(error);
		}
	}

	async function purgeChosen() {
		await run.start({ ids: selection, query: {} }, { kind: 'purge' });
	}

	const purgeText = $derived.by(() => {
		if (selection.length !== 1)
			return m.trash_purge_many({ documents: bulkDocuments(selection.length) });
		const one = list.items.find((item) => item.id === selection[0]);
		return one
			? m.trash_purge_one({ title: quoted(one.title) })
			: m.trash_purge_many({ documents: bulkDocuments(1) });
	});

	const spaceOf = (document: Document) => {
		const space = lookup.value?.spaces.find((each) => each.id === document.space_id);
		return space ? spaceLabel(space, users, session.user?.id) : '';
	};
	// Contact and type below the title, "Kein Kontakt" as on the cards of the list.
	const metaOf = (document: Document) =>
		[
			document.contact_id
				? lookup.value?.contacts.find((contact) => contact.id === document.contact_id)?.name
				: m.doc_no_contact(),
			lookup.value?.documentTypes.find((type) => type.id === document.document_type_id)?.name
		]
			.filter(Boolean)
			.join(' · ');
</script>

<svelte:head><title>{m.trash_title()} · {m.app_name()}</title></svelte:head>

<!-- What to choose at once, as in the documents list: the page, none; and the end of the mode.
Before the count on a desktop, after it on a phone. -->
{#snippet chooser()}
	<SelectionChooser disabled={busy}>
		<DropdownMenu.Item onSelect={choosePage}>{m.bulk_select_page()}</DropdownMenu.Item>
		<DropdownMenu.Item disabled={selection.length === 0} onSelect={() => chosen.clear()}>
			{m.bulk_select_none()}
		</DropdownMenu.Item>
		<DropdownMenu.Separator />
		<DropdownMenu.Item onSelect={endSelecting}>{m.bulk_mode_end()}</DropdownMenu.Item>
	</SelectionChooser>
{/snippet}

<!-- Before the count: the X that ends the mode and, on a desktop, the chooser. -->
{#snippet lead()}
	<IconButton size="sm" label={m.bulk_mode_end()} onclick={endSelecting}>
		<X aria-hidden="true" />
	</IconButton>
	{#if !phone.current}{@render chooser()}{/if}
{/snippet}

<!-- How far an action has come, what the last one skipped, and how to choose. -->
{#snippet hint()}
	<BulkHint {run}>
		{#if selection.length === 0 && !run.last}{m.bulk_tap_hint()}{/if}
	</BulkHint>
{/snippet}

{#snippet actions()}
	{#if admin}
		<Button
			variant="outline"
			size="sm"
			class="text-destructive"
			disabled={selection.length === 0}
			onclick={() => (asking = true)}
		>
			<Trash2 aria-hidden="true" />
			{m.trash_purge()}
		</Button>
	{/if}
	{#if restorableAny}
		<Button size="sm" disabled={!restorableChosen} onclick={restoreChosen}>
			<RotateCcw aria-hidden="true" />
			{m.trash_restore()}
		</Button>
	{/if}
{/snippet}

{#snippet bar()}
	<SelectionBar
		count={m.selection_selected({ count: formatNumber(selection.length) })}
		{busy}
		{lead}
		trail={phone.current && !busy ? chooser : undefined}
		hint={busy || run.last || selection.length === 0 ? hint : undefined}
		actions={busy || !selectable ? undefined : actions}
	/>
{/snippet}

<!-- A list of documents (web/DESIGN.md, "Beam"): the title with the lines below it is the link,
named by the title, without the eye; a click shows the document in the Beam, a double click or a
long press opens it. In the selection mode it is the label of the row's box instead, which starts
it: a tap chooses it. -->
{#snippet title(document: Document, below: Snippet<[Document]>, className: string)}
	<DocumentLink
		href={documentHref(document.id)}
		choosing={selecting}
		labelledby="{uid}-{document.id}"
		onview={() =>
			openBeam(
				list.items.map((item) => item.id),
				document.id,
				m.trash_title()
			)}
		class={selecting
			? cn(
					'flex min-w-0 flex-1 gap-3 rounded-lg',
					phone.current ? 'items-start' : 'min-h-10 items-center'
				)
			: cn('group flex min-w-0 flex-col rounded-lg', className)}
	>
		{#if selecting}
			<ChoiceBox
				class={cn('shrink-0', phone.current && 'mt-0.5')}
				checked={chosen.has(document.id)}
				aria-label={m.bulk_select_document({ title: document.title })}
				onchange={(event) => chosen.turn(document.id, event.currentTarget.checked)}
			/>
			<span class={cn('flex min-w-0 flex-1 flex-col', className)}>
				{@render heading(document, below)}
			</span>
		{:else}
			{@render heading(document, below)}
		{/if}
	</DocumentLink>
{/snippet}

<!-- The title, underlined under the pointer where it is a link, and the lines below it. -->
{#snippet heading(document: Document, below: Snippet<[Document]>)}
	<span
		id="{uid}-{document.id}"
		class="truncate text-sm font-medium underline-offset-2 group-hover:underline"
	>
		{document.title}
	</span>
	{@render below(document)}
{/snippet}

<!-- Below the title of a row on a phone: contact · type · space, why and since when, until when. -->
{#snippet phoneLines(document: Document)}
	<span class="truncate text-meta text-muted-foreground">
		{[metaOf(document), spaceOf(document)].filter(Boolean).join(' · ')}
	</span>
	{#if document.trash}
		<span class="text-meta text-muted-foreground">
			{trashReason(document.trash, users)} · {formatDate(document.trash.trashed_at)}
		</span>
		<span class="text-meta text-muted-foreground">
			{m.trash_col_purge()}: {formatDate(document.trash.purge_at)} ({leftUntil(
				document.trash.purge_at
			)})
		</span>
	{/if}
{/snippet}

<!-- Below the title in the table: contact · type. -->
{#snippet tableLines(document: Document)}
	{#if metaOf(document)}
		<span class="truncate text-xs text-muted-foreground">{metaOf(document)}</span>
	{/if}
{/snippet}

{#snippet restoreButton(document: Document)}
	{#if restorable(document)}
		<Button
			variant="outline"
			size="sm-phone-icon"
			class="shrink-0"
			busy={restoring === document.id}
			disabled={restoring !== null && restoring !== document.id}
			aria-label={m.trash_restore_named({ title: document.title })}
			onclick={() => restore(document)}
		>
			<RotateCcw aria-hidden="true" />
			<span class="max-sm:sr-only">{m.trash_restore()}</span>
		</Button>
	{/if}
{/snippet}

<div class="flex flex-col gap-6">
	<PageHeader
		title={m.trash_title()}
		back={{ href: PAGES.documents, label: m.nav_documents() }}
		{subtitle}
	>
		{#snippet actions()}
			{#if list.items.length > 0 && (selectable || selecting)}
				<SelectionMode
					on={selecting}
					onchange={(on) => (on ? (selectionMode = true) : endSelecting())}
				/>
			{/if}
		{/snippet}
	</PageHeader>

	{#if selecting && !phone.current}{@render bar()}{/if}

	{#if list.error && !list.loaded}
		<LoadProblem problem={describeError(list.error)} onretry={() => list.reload()} />
	{:else if !list.loaded}
		<Loading />
	{:else if list.empty}
		<EmptyNote>{m.trash_empty()}</EmptyNote>
	{:else}
		{#if phone.current}
			<Card.Root size="flush" class="overflow-hidden">
				<ul class="divide-y" aria-label={m.trash_title()}>
					{#each list.items as document (document.id)}
						<!-- In the mode the whole row chooses, its edge too; the box is the keyboard's way. -->
						<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
						<li
							class={cn(
								'flex items-start gap-3 px-4 py-3',
								selecting && 'cursor-pointer',
								chosen.has(document.id) && 'bg-panel'
							)}
							onclick={selecting ? (event) => chooseRow(event, document.id) : undefined}
						>
							{@render title(document, phoneLines, 'flex-1 gap-0.5')}
							{#if !selecting}{@render restoreButton(document)}{/if}
						</li>
					{/each}
				</ul>
			</Card.Root>
		{:else}
			<Card.Root size="flush" class="overflow-hidden">
				<Table.Root class="table-fixed" label={m.trash_title()} aria-label={m.trash_title()}>
					<Table.Header>
						<Table.Row>
							<Table.Head class="pl-4">{m.trash_col_document()}</Table.Head>
							<Table.Head class="w-36">{m.field_space()}</Table.Head>
							<Table.Head class="w-56">{m.trash_col_trashed()}</Table.Head>
							<Table.Head class="w-32">{m.trash_col_purge()}</Table.Head>
							{#if !selecting}<Table.Head class="w-40 pr-4"></Table.Head>{/if}
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each list.items as document (document.id)}
							{@const trash = document.trash}
							<Table.Row
								class={cn(
									'h-14',
									selecting && 'cursor-pointer',
									chosen.has(document.id) && 'bg-panel'
								)}
								onclick={selecting ? (event) => chooseRow(event, document.id) : undefined}
							>
								<Table.Cell class="pl-4">
									{@render title(document, tableLines, 'min-h-10 justify-center')}
								</Table.Cell>
								<Table.Cell class="truncate text-sm">{spaceOf(document)}</Table.Cell>
								<!-- Why it lies there, and when it was put there below, as the purge's date
								has how long is left. -->
								<Table.Cell class="whitespace-normal">
									{#if trash}
										<span class="flex flex-col">
											<span class="text-sm">{trashReason(trash, users)}</span>
											<span class="text-xs text-muted-foreground tabular-nums">
												{formatMoment(trash.trashed_at, 'short')}
											</span>
										</span>
									{/if}
								</Table.Cell>
								<Table.Cell>
									{#if trash}
										<span class="flex flex-col">
											<span class="text-sm tabular-nums">{formatDate(trash.purge_at)}</span>
											<span class="text-xs text-muted-foreground">{leftUntil(trash.purge_at)}</span>
										</span>
									{/if}
								</Table.Cell>
								{#if !selecting}
									<Table.Cell class="pr-4 text-right">{@render restoreButton(document)}</Table.Cell>
								{/if}
							</Table.Row>
						{/each}
					</Table.Body>
				</Table.Root>
			</Card.Root>
		{/if}
		{#if list.hasMore}
			<div class="flex justify-center">
				<Button variant="outline" disabled={list.loading} onclick={() => list.more()}>
					{m.load_more()}
				</Button>
			</div>
		{/if}
	{/if}

	{#if selecting && phone.current}{@render bar()}{/if}
</div>

<ConfirmDialog
	bind:open={asking}
	title={m.trash_purge_title()}
	description={purgeText}
	confirmLabel={m.trash_purge()}
	onconfirm={purgeChosen}
/>

<BulkSkipped operation={run.skipped} known={list.items} onclose={() => (run.skipped = null)} />
