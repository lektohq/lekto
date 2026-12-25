<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes-documents.md`.
	import CheckCheck from '@lucide/svelte/icons/check-check';
	import Upload from '@lucide/svelte/icons/upload';
	import { onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { beforeNavigate, goto } from '$app/navigation';
	import { page } from '$app/state';
	import { documentHref } from '#lib/addresses.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import InboxRow from '#lib/components/InboxRow.svelte';
	import GroupTitle from '#lib/components/documents/GroupTitle.svelte';
	import { GROUP_TITLES, documentsOnce, groupTone, sections } from '#lib/inbox-groups.ts';
	import TabBar from '#lib/components/TabBar.svelte';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import UploadDialog from '#lib/components/UploadDialog.svelte';
	import UploadSummary from '#lib/components/UploadSummary.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { coalesced, LIST_PAUSE_MS } from '#lib/coalesce.ts';
	import { entryState, ownState } from '#lib/entry-state.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { listRefresh } from '#lib/list-events.ts';
	import { inbox, type InboxSummary } from '#lib/inbox.svelte.ts';
	import { inboxTabHref, inboxTabOf, type InboxItem, type InboxTab } from '#lib/inbox-view.ts';
	import { readDrop } from '#lib/intake.ts';
	import { shortcutWay } from '#lib/key-shortcut.ts';
	import { listKeys } from '#lib/list-keys.ts';
	import { oneWay, SHORTCUTS } from '#lib/shortcuts.ts';
	import { PageLookup } from '#lib/lookup.svelte.ts';
	import { ListPlace, type Place } from '#lib/list-place.svelte.ts';
	import { PagedList } from '#lib/paging.svelte.ts';
	import { returnTo } from '#lib/return-to.svelte.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { scope } from '#lib/scope.svelte.ts';
	import { uploads } from '#lib/upload.svelte.ts';
	import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import LoadMore from '#lib/components/LoadMore.svelte';

	// The inbox, the way in: documents come here by the upload button (with the dialog) or by
	// dropping files and folders on the page (at once into the personal space; not on a phone),
	// and everything new stands here until a person saw it or decided, by tab (`?tab=`; none:
	// all that is open). Documents in processing with their progress, yellow and red ones to
	// decide, new ones (green by themselves) calmly with "seen", and what left in the last 14
	// days. Live: events refresh the list (progress too) and the counts.
	const tab = $derived(inboxTabOf(page.url.searchParams));
	// The names the rows show; without them the rows stand as they are.
	const lookup = new PageLookup();
	// The document whose row runs an action.
	let busy = $state<string | null>(null);
	let askAll = $state(false);
	let dragging = $state(false);
	// Dropping on the page: not on a phone, and not while the dialog takes drops itself.
	const droppable = $derived(!phone.current && !uploadDialog.open);

	$effect(() => {
		if (!droppable) dragging = false;
	});

	function carriesFiles(event: DragEvent): boolean {
		return [...(event.dataTransfer?.types ?? [])].includes('Files');
	}

	// While files are dragged over the page the overlay covers it; it alone sees them leave.
	function dragOver(event: DragEvent) {
		if (!carriesFiles(event)) return;
		// Never let the browser open a dropped file instead of the app.
		event.preventDefault();
		if (event.dataTransfer) event.dataTransfer.dropEffect = droppable ? 'copy' : 'none';
		if (droppable) dragging = true;
	}

	function drop(event: DragEvent) {
		if (!carriesFiles(event)) return;
		event.preventDefault();
		dragging = false;
		if (!droppable || !event.dataTransfer) return;
		readDrop(event.dataTransfer).then((intake) => uploads.add(intake), reportError);
	}

	const list = new PagedList<InboxItem>(async (cursor) => {
		const data = await unwrap(
			api.GET('/api/v1/inbox', {
				params: {
					query: {
						tab: tab ?? undefined,
						cursor: (cursor as string | null) ?? undefined,
						all_users: scope.query
					}
				}
			})
		);
		return { items: data.items, next: data.next_cursor };
	});

	$effect(() => {
		void tab;
		void scope.allUsers;
		void list.reload();
	});

	// An event reads the list again where it stands, at most once in a while; so does a reconnect
	// of the event stream.
	const refresh = coalesced(() => void list.refresh(), LIST_PAUSE_MS);
	onChange(() => events.generation, refresh);

	// Again when an admin switches the reach.
	onChange(
		() => scope.allUsers,
		() => void lookup.load()
	);

	// Back from a document one stands where one stood (`lib/list-place.svelte.ts`), with as
	// many documents as "Mehr laden" had brought: the back button brings the place in the
	// snapshot, the document's way back in its history entry; the focus on that document.
	const place = new ListPlace();
	const standing = (): Place => ({ y: window.scrollY, loaded: list.items.length });
	export const snapshot = {
		capture: standing,
		restore: (kept: Place) => place.want(kept)
	};
	beforeNavigate(() => returnTo.rememberPlace('inbox', standing()));
	$effect(() => {
		const wanted = place.wanted;
		if (!wanted || !list.loaded || list.loading) return;
		if (list.hasMore && !list.error && list.items.length < (wanted.loaded ?? 0)) void list.more();
		else void place.reach(() => listElement);
	});

	onMount(() => {
		place.want(entryState().place);
		place.cameFrom(returnTo.takeDocument());
		// U from another page leads here with its wish in the history entry (`GlobalShortcuts`):
		// the dialog "Hochladen" opens, and the wish leaves the entry, so that Back and Forward to
		// it show the inbox without the dialog.
		if (entryState().upload) {
			uploadDialog.open = true;
			const state = ownState(entryState());
			delete state.upload;
			void goto(page.url.href, { shallow: true, replace: true, state, persistState: true });
		}
		void lookup.load();
		// A step of a document being processed reads the list only if the inbox shows that
		// document (`lib/list-events.ts`).
		const stop = events.subscribe((event) => {
			const wanted = listRefresh(event, (id) => list.items.some((item) => item.document.id === id));
			if (wanted !== 'none') refresh();
		});
		return () => {
			refresh.cancel();
			stop();
			// The dialog belongs to the inbox: away from it, it is closed.
			uploadDialog.open = false;
		};
	});

	// After seen or new again the list is read again where it stands: the document leaves it, the
	// others stay, with the focus on the next one.
	async function changed() {
		await Promise.all([list.refresh(), inbox.refresh()]);
	}

	async function more() {
		await list.more();
		if (list.error instanceof ApiError && list.error.status === 422) await list.reload();
	}

	async function mark(id: string, seen: boolean) {
		busy = id;
		try {
			const params = { params: { path: { id } } };
			await unwrap(
				seen
					? api.PUT('/api/v1/documents/{id}/seen', params)
					: api.DELETE('/api/v1/documents/{id}/seen', params)
			);
			toast.success(seen ? m.inbox_seen_done() : m.inbox_unseen_done());
			await changed();
		} catch (error) {
			reportError(error);
		} finally {
			busy = null;
		}
	}

	async function markAll() {
		const { marked } = await unwrap(
			api.POST('/api/v1/inbox/seen', { params: { query: { all_users: scope.query } } })
		);
		toast.success(m.inbox_all_seen_done({ count: formatNumber(marked) }));
		void changed();
	}

	const TABS: { tab: InboxTab | null; label: () => string; count: (s: InboxSummary) => number }[] =
		[
			{ tab: null, label: m.inbox_all, count: (summary) => summary.open },
			{ tab: 'new', label: m.inbox_new, count: (summary) => summary.new },
			{ tab: 'review', label: m.inbox_review, count: (summary) => summary.review },
			{ tab: 'intervene', label: m.inbox_intervene, count: (summary) => summary.intervene },
			{ tab: 'processing', label: m.inbox_processing, count: (summary) => summary.processing },
			{ tab: 'done', label: m.inbox_done, count: (summary) => summary.done }
		];
	// J, K, Shift+Enter and M through the list (`lib/list-keys.ts`): M for a new one, as its
	// button; 1 to 6 to the tabs.
	let listElement = $state<HTMLElement | null>(null);
	const listKey = listKeys({
		list: () => listElement,
		open: (id) => void goto(documentHref(id, 'inbox')),
		seen: (id) => {
			const item = list.items.find((entry) => entry.document.id === id);
			if (item?.tab === 'new' && busy === null) void mark(id, true);
		}
	});

	function keydown(event: KeyboardEvent) {
		const at = shortcutWay(event, SHORTCUTS.inboxTabs);
		if (at >= 0) {
			event.preventDefault();
			void goto(inboxTabHref(TABS[at].tab));
			return;
		}
		void listKey(event);
	}

	const EMPTY: Record<InboxTab | 'all', () => string> = {
		all: m.inbox_empty,
		new: m.inbox_empty_new,
		review: m.inbox_empty_review,
		intervene: m.inbox_empty_intervene,
		processing: m.inbox_empty_processing,
		done: m.inbox_empty_done
	};
	const fresh = $derived(inbox.summary?.new ?? 0);
	// By group (web/DESIGN.md, "Inbox"): titles where the tab holds several groups; a tab of one
	// group needs none, and done is not grouped.
	const titled = $derived(tab === null || tab === 'review');
	const grouped = $derived(sections(list.items));
</script>

<svelte:head><title>{m.nav_inbox()} · {m.app_name()}</title></svelte:head>

<svelte:window ondragenter={dragOver} ondragover={dragOver} ondrop={drop} onkeydown={keydown} />

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_inbox()} subtitle={m.upload_page_hint()} subtitleClass="max-sm:hidden">
		{#snippet actions()}
			<ShortcutTip shortcut={SHORTCUTS.upload} label={m.upload_title()}>
				{#snippet children(props)}
					<Button {...props} onclick={() => (uploadDialog.open = true)}>
						<Upload aria-hidden="true" />
						{m.upload_title()}
					</Button>
				{/snippet}
			</ShortcutTip>
		{/snippet}
	</PageHeader>

	<UploadSummary />

	<div class="flex flex-wrap items-center justify-between gap-3">
		<TabBar
			label={m.inbox_tabs_label()}
			tabs={TABS.map((entry, index) => ({
				key: entry.tab ?? '',
				href: inboxTabHref(entry.tab),
				label: entry.label(),
				count: inbox.summary ? entry.count(inbox.summary) : 0,
				shortcut: oneWay(SHORTCUTS.inboxTabs, index)
			}))}
			current={tab ?? ''}
			class="min-w-0 flex-1 basis-80"
		/>
		{#if (tab === null || tab === 'new') && fresh > 0}
			<Button variant="ghost" onclick={() => (askAll = true)}>
				<CheckCheck aria-hidden="true" />
				{m.inbox_all_seen()}
			</Button>
		{/if}
	</div>

	{#if list.error && !list.loaded}
		<LoadProblem problem={describeError(list.error)} onretry={() => list.reload()} />
	{:else if !list.loaded}
		<Loading />
	{:else if list.empty}
		<!-- The owl only when nothing at all waits (web/DESIGN.md, "Logo and owl"). -->
		<EmptyNote mascot={!tab}>{EMPTY[tab ?? 'all']()}</EmptyNote>
	{:else}
		<div bind:this={listElement} class="flex flex-col gap-6" aria-busy={list.loading}>
			{#each grouped as section (section.group ?? 'all')}
				{@const group = titled ? section.group : null}
				<section class="flex flex-col gap-3" aria-label={group ? GROUP_TITLES[group]() : undefined}>
					{#if group}
						<GroupTitle
							tone={groupTone(group)}
							count={formatNumber(inbox.summary?.groups[group] ?? section.items.length)}
						>
							{GROUP_TITLES[group]()}
						</GroupTitle>
					{/if}
					<ul class="flex flex-col gap-2">
						{#each section.items as item (`${item.document.id}:${item.group}`)}
							<li class="scroll-my-24" data-list-item={item.document.id}>
								<InboxRow
									{item}
									lookup={lookup.value}
									grouped={group !== null}
									busy={busy === item.document.id}
									onseen={(id) => mark(id, true)}
									onunseen={(id) => mark(id, false)}
									onview={(id) =>
										openBeam(documentsOnce(list.items), id, m.nav_inbox(), {
											origin: 'inbox',
											source: { kind: 'review' }
										})}
								/>
							</li>
						{/each}
					</ul>
				</section>
			{/each}
		</div>
		<LoadMore {list} onmore={more} />
	{/if}
</div>

<ConfirmDialog
	bind:open={askAll}
	title={m.inbox_all_seen_title()}
	description={fresh === 1
		? m.inbox_all_seen_text_one()
		: m.inbox_all_seen_text({ count: formatNumber(fresh) })}
	confirmLabel={m.inbox_all_seen_confirm()}
	destructive={false}
	onconfirm={markAll}
/>

<UploadDialog bind:open={uploadDialog.open} />

{#if dragging}
	<div
		role="presentation"
		class="fixed inset-0 z-50 grid place-items-center bg-background/85 p-6 backdrop-blur-sm"
		ondragleave={() => (dragging = false)}
	>
		<!-- The dashed box that says where things go (web/DESIGN.md, "States"). -->
		<EmptyNote class="pointer-events-none max-w-xl border-primary">
			{#snippet icon()}<Upload class="size-9 text-brand" aria-hidden="true" />{/snippet}
			<span class="block text-lg font-semibold text-foreground">{m.upload_drop_overlay()}</span>
			<span class="mt-1 block text-sm">{m.upload_drop_overlay_hint()}</span>
		</EmptyNote>
	</div>
{/if}
