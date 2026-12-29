<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes-documents.md`.
	import CheckCheck from '@lucide/svelte/icons/check-check';
	import Upload from '@lucide/svelte/icons/upload';
	import { onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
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
	import BulkSkipped from '#lib/components/BulkSkipped.svelte';
	import InboxBulkBar from '#lib/components/InboxBulkBar.svelte';
	import InboxRow from '#lib/components/InboxRow.svelte';
	import SelectionMode from '#lib/components/SelectionMode.svelte';
	import GroupTitle from '#lib/components/documents/GroupTitle.svelte';
	import { GROUP_TITLES, documentsOnce, groupTone, sections } from '#lib/inbox-groups.ts';
	import TabBar from '#lib/components/TabBar.svelte';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import SharedWaiting from '#lib/components/SharedWaiting.svelte';
	import UploadDialog from '#lib/components/UploadDialog.svelte';
	import UploadSummary from '#lib/components/UploadSummary.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { MAX_CHOSEN } from '#lib/bulk.ts';
	import {
		BulkRun,
		type BulkAction,
		type BulkOperation,
		type BulkSelection
	} from '#lib/bulk.svelte.ts';
	import { Chosen } from '#lib/chosen.svelte.ts';
	import { coalesced } from '#lib/coalesce.ts';
	import { entryState, ownState } from '#lib/entry-state.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { listRefresh } from '#lib/list-events.ts';
	import { inbox } from '#lib/inbox.svelte.ts';
	import {
		inboxTabHref,
		inboxTabOf,
		TAB_BAR,
		type InboxItem,
		type InboxTab
	} from '#lib/inbox-view.ts';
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
	import { cn } from '#lib/utils.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import LoadMore from '#lib/components/LoadMore.svelte';

	// The inbox, the way in: documents come here by the upload button (with the dialog) or by
	// dropping files and folders on the page (at once into the personal space; not on a phone),
	// and everything new stands here until a person saw it or decided, by tab (`?tab=`; none:
	// all that is open). Documents in processing with their progress, yellow and red ones to
	// decide, new ones (green by themselves) calmly with "seen", and what left in the last 14
	// days. Live: events refresh the list (progress too) and the counts. Under the tabs of what a
	// person decides, "Auswählen" turns on the selection mode, whose bar processes many again.
	const tab = $derived(inboxTabOf(page.url.searchParams));
	// The names the rows show; without them the rows stand as they are.
	const lookup = new PageLookup();
	// The documents whose rows run an action.
	const busy = new SvelteSet<string>();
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

	// An event reads the list again where it stands, at most once in a while; so do an action on
	// many, whose own events come with it, and a reconnect of the event stream. The pages shown so
	// far stay, and with them what is chosen.
	const refresh = coalesced(
		() => void refreshed(),
		() => run.pause
	);
	function changedMany() {
		refresh();
		inbox.refreshSoon();
	}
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
			run.stop();
			// The dialog belongs to the inbox: away from it, it is closed.
			uploadDialog.open = false;
		};
	});

	// Documents chosen to be processed again (web/DESIGN.md, "Inbox"), in the selection mode of
	// the tabs of what a person decides: by id, a document in several groups once, or every one
	// under the tab (`all`). Another tab or reach ends the mode; what left the tab is let go of,
	// and what an action took once it ends: what was chosen while it ran stays.
	const CHOOSING: readonly (InboxTab | null)[] = ['review', 'intervene'];
	const deciding = $derived(CHOOSING.includes(tab) ? (tab as 'review' | 'intervene') : null);
	let selectionMode = $state(false);
	const selecting = $derived(selectionMode && deciding !== null);
	const chosen = new Chosen();
	let all = $state(false);
	const run = new BulkRun({
		onended: (taken) => {
			if (taken) chosen.drop(taken);
			else all = false;
		},
		onchanged: changedMany,
		ondetails: (operation) => (skipped = operation)
	});
	// The action whose skipped documents are shown ("Details").
	let skipped = $state<BulkOperation | null>(null);
	const loaded = $derived(documentsOnce(list.items));
	const total = $derived(deciding === null ? null : (inbox.summary?.[deciding] ?? null));
	// "Alle … auswählen" is worth offering: more stand there than are loaded, or more are loaded
	// than one action takes by id.
	const beyondLoaded = $derived(
		total !== null && ((list.hasMore && total > loaded.length) || loaded.length > MAX_CHOSEN)
	);
	const isChosen = (id: string) => all || chosen.has(id);

	function choose(id: string, on: boolean) {
		if (all) {
			// One taken out of all: the loaded ones stay chosen, the rest under the tab not.
			all = false;
			chosen.addAll(loaded);
		}
		chosen.turn(id, on);
	}

	// A click anywhere in a row chooses it; its box and the label of it turn it themselves.
	function chooseRow(event: MouseEvent, id: string) {
		if (event.target instanceof Element && event.target.closest('label, input')) return;
		choose(id, !isChosen(id));
	}

	function chooseAll() {
		chosen.clear();
		all = true;
	}

	function letGo() {
		chosen.clear();
		all = false;
	}

	function endSelecting() {
		selectionMode = false;
		letGo();
	}

	onChange(() => `${tab} ${scope.allUsers}`, endSelecting);

	/** The choice as the API takes it; the tab lists the hidden documents too. */
	function selection(): BulkSelection {
		if (!all || deciding === null) return { ids: [...chosen], query: {} };
		const query = { inbox_tab: deciding, hidden: 'any' as const, all_users: scope.query };
		return { ids: null, query };
	}

	async function refreshed() {
		const before = loaded;
		if (await list.refresh()) chosen.follow(before, loaded, list.hasMore);
	}

	// After seen or new again the list is read again where it stands: the document leaves it, the
	// others stay, with the focus on the next one.
	async function changed() {
		await Promise.all([refreshed(), inbox.refresh()]);
	}

	async function more() {
		const before = loaded;
		await list.more();
		if (list.error instanceof ApiError && list.error.status === 422) await list.reload();
		// The next page may bring those shown anew (`PagedList.more`).
		chosen.follow(before, loaded, list.hasMore);
	}

	async function mark(id: string, seen: boolean) {
		busy.add(id);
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
			busy.delete(id);
		}
	}

	async function markAll() {
		const { marked } = await unwrap(
			api.POST('/api/v1/inbox/seen', { params: { query: { all_users: scope.query } } })
		);
		toast.success(m.inbox_all_seen_done({ count: formatNumber(marked) }));
		changedMany();
	}

	// J, K, Shift+Enter, X and M through the list (`lib/list-keys.ts`): X turns on the selection
	// mode where there is one, M for a new one, as its button; 1 to 6 to the tabs.
	let listElement = $state<HTMLElement | null>(null);
	const listKey = listKeys({
		list: () => listElement,
		open: (id) => void goto(documentHref(id, 'inbox')),
		choose: (id) => {
			if (deciding === null || run.busy) return;
			selectionMode = true;
			choose(id, !isChosen(id));
		},
		seen: (id) => {
			const item = list.items.find((entry) => entry.document.id === id);
			if (item?.tab === 'new' && !busy.has(id)) void mark(id, true);
		}
	});

	function keydown(event: KeyboardEvent) {
		const at = shortcutWay(event, SHORTCUTS.inboxTabs);
		if (at >= 0) {
			event.preventDefault();
			void goto(inboxTabHref(TAB_BAR[at].tab));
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

{#snippet bulkBar()}
	{#if deciding !== null}
		<InboxBulkBar
			tab={deciding === 'review' ? m.inbox_review() : m.inbox_intervene()}
			count={run.operation?.total ?? (all ? (total ?? loaded.length) : chosen.size)}
			{all}
			total={beyondLoaded ? total : null}
			{run}
			start={(action: BulkAction) => run.start(selection(), action)}
			onloaded={() => !all && chosen.addAll(loaded)}
			onall={chooseAll}
			onclear={letGo}
			onend={endSelecting}
		/>
	{/if}
{/snippet}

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
	<SharedWaiting />

	<div class="flex flex-wrap items-center justify-between gap-3">
		<TabBar
			label={m.inbox_tabs_label()}
			tabs={TAB_BAR.map((entry, index) => ({
				key: entry.tab ?? '',
				href: inboxTabHref(entry.tab),
				label: entry.label(),
				count: inbox.summary ? entry.count(inbox.summary) : 0,
				shortcut: oneWay(SHORTCUTS.inboxTabs, index)
			}))}
			current={tab ?? ''}
			class="min-w-0 flex-1 {deciding === null ? 'basis-80' : 'basis-0'}"
		/>
		{#if (tab === null || tab === 'new') && fresh > 0}
			<Button variant="ghost" onclick={() => (askAll = true)}>
				<CheckCheck aria-hidden="true" />
				{m.inbox_all_seen()}
			</Button>
		{/if}
		{#if deciding !== null}
			<SelectionMode
				icon={phone.current}
				on={selecting}
				onchange={(on) => (on ? (selectionMode = true) : endSelecting())}
			/>
		{/if}
	</div>

	{#if selecting && !phone.current}{@render bulkBar()}{/if}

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
							<!-- In the mode the whole row chooses, its edge too; the box is the keyboard's way. -->
							<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
							<li
								class={cn('scroll-my-24', selecting && 'cursor-pointer')}
								data-list-item={item.document.id}
								onclick={selecting ? (event) => chooseRow(event, item.document.id) : undefined}
							>
								<InboxRow
									{item}
									lookup={lookup.value}
									grouped={group !== null}
									busy={busy.has(item.document.id)}
									chosen={selecting && isChosen(item.document.id)}
									onchoose={selecting ? (on) => choose(item.document.id, on) : undefined}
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

	{#if selecting && phone.current}{@render bulkBar()}{/if}
</div>

<BulkSkipped operation={skipped} lookup={lookup.value} onclose={() => (skipped = null)} />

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
