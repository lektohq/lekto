<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { toast } from 'svelte-sonner';
	import { TEXT_HINT, type TextHint } from '#lib/viewer/text-hint.ts';
	import { leaveDocument } from '#lib/way-back.ts';
	import PageTitle from '#lib/components/page/PageTitle.svelte';
	import File from '@lucide/svelte/icons/file';
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import SquarePen from '@lucide/svelte/icons/square-pen';
	import TextAlignStart from '@lucide/svelte/icons/text-align-start';
	import { type Snippet, onMount, setContext, tick, untrack } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import { BASE } from '#lib/base.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import DocumentFacts from '#lib/components/document/DocumentFacts.svelte';
	import DocumentFiles from '#lib/components/document/DocumentFiles.svelte';
	import KeepingCard from '#lib/components/document/KeepingCard.svelte';
	import DocumentForm from '#lib/components/document/DocumentForm.svelte';
	import DocumentHeader from '#lib/components/document/DocumentHeader.svelte';
	import DocumentProcessing from '#lib/components/document/DocumentProcessing.svelte';
	import DocumentText from '#lib/components/document/DocumentText.svelte';
	import DocumentPages from '#lib/components/document/DocumentPages.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import TabBar from '#lib/components/TabBar.svelte';
	import ToTop from '#lib/components/ToTop.svelte';
	import { documentHref } from '#lib/candidates.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import {
		inboxDocument,
		INBOX_PAGE_MAX,
		INBOX_PLACES_MAX,
		dropPlace,
		keepPlace,
		keepPlaces,
		laterReveals,
		neighbours,
		nextDecision,
		type InboxPlace,
		LEFT,
		type Left,
		pageHref,
		pageOf,
		type Right,
		shortIdOf,
		tabHref,
		tabOf,
		type Mark,
		type Place,
		type Review,
		type Tab,
		type View,
		hasArchive,
		viewHref,
		viewOf
	} from '#lib/document-view.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { coalesced } from '#lib/coalesce.ts';
	import { events, NODE_EVENTS, type DocumentEvent } from '#lib/events.svelte.ts';
	import { firstEntries } from '#lib/inbox-groups.ts';
	import { inbox as inboxSummary } from '#lib/inbox.svelte.ts';
	import { PageLookup } from '#lib/lookup.svelte.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { isShortcut, shortcutWay } from '#lib/key-shortcut.ts';
	import { oneWay, SHORTCUTS } from '#lib/shortcuts.ts';
	import { canChange, canEdit } from '#lib/permissions.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { scope } from '#lib/scope.svelte.ts';
	import { returnTo } from '#lib/return-to.svelte.ts';
	import { listPlaces as placesOfList } from '#lib/list-places.ts';
	import { hasText, pipeline, type GraphNode } from '#lib/pipeline.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import {
		factCounts,
		spanMarks,
		type CodeFacts,
		type CodePlace,
		type Facts,
		type Span
	} from '#lib/facts.ts';
	import { adviceText, visionAvailable, type Reading, type Vision } from '#lib/vision.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import DocumentPlace from '#lib/components/document/DocumentPlace.svelte';
	import DocumentBackLink from '#lib/components/document/DocumentBackLink.svelte';
	import Loading from '#lib/components/Loading.svelte';

	type Document = components['schemas']['DocumentDetails'];

	// One view for every document, from the inbox and from the list: the document (on the left
	// its pages or its text, on the right its details or its facts), its properties (the file
	// passport) and its processing. The view of the document tab is in the link; without one,
	// the pages and the details: the browser remembers none.
	const id = $derived(page.params.id ?? '');
	const tab = $derived(tabOf(page.url));
	const view = $derived(viewOf(page.url));
	const fromInbox = $derived(page.url.searchParams.get('from') === 'inbox');
	// Opened from the document list: previous/next among its documents (`lib/list-places.ts`).
	const fromList = $derived(page.url.searchParams.get('from') === 'list');
	/** Leaving the document (deleted, handed over): the event of its deletion changes nothing.
	 * Another document opened is not left. */
	let leaving = false;
	// The document read last, with its review, reading and facts; shown while it is the one of
	// the address (`document?.id === id`).
	let document = $state<Document | null>(null);
	let review = $state<Review | null>(null);
	// The names the view shows; a load that fails says so in a toast.
	const pageLookup = new PageLookup(reportError);
	const lookup = $derived(pageLookup.value);
	let graph = $state<GraphNode[]>([]);
	let vision = $state<Vision | null>(null);
	let reading = $state<Reading | null>(null);
	let facts = $state<Facts | null>(null);
	// A code shown on its page from the content (`Auf der Seite zeigen`).
	let codeMarks = $state<Mark[]>([]);
	// The open documents of the inbox, in its order, opened from there.
	let inboxPlaces = $state<InboxPlace[] | null>(null);
	let inboxReady: Promise<void> = Promise.resolve();
	// The documents of the list, in its order, opened from there; and the reach they were read
	// in (an admin's switch makes it another list).
	let listPlaces = $state<{ id: string }[] | null>(null);
	let listReach: boolean | null = null;
	// Documents of the list found gone when opened (out of reach, no event said so): left out
	// once one steps on from them.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const gone = new Set<string>();
	let problem = $state<unknown>(null);
	// Each pane on the right marks what it holds in the one on the left: the form its fields'
	// quotes, on the pages (`marks`) and in the text (`fieldQuotes`); the facts where they
	// stand, on the pages (`factMarks`) and in the text (`textMarks`).
	let marks = $state<Mark[]>([]);
	let fieldQuotes = $state<string[]>([]);
	let factMarks = $state<Mark[]>([]);
	let textMarks = $state<Span[]>([]);
	// On a phone one pane at a time: the left one or the right one, chosen in the bar of four.
	let side = $state<'left' | 'right'>('left');
	// Where one stands in the pages and in the text, for the way back to the top on a phone.
	let pagesAt = $state({ current: 0, total: 0 });
	let textAt = $state({ current: 0, total: 0 });
	const leftAt = $derived(view.left === 'pages' ? pagesAt : textAt);
	let panes = $state<HTMLDivElement | null>(null);
	let viewer = $state<DocumentPages | null>(null);
	// The pages are images; the pane's "Text" shows what they say (`text-hint.ts`).
	setContext<TextHint>(TEXT_HINT, () => m.pages_text_hint());
	let textPane = $state<DocumentText | null>(null);
	let header = $state<DocumentHeader | null>(null);

	const user = $derived(session.user);
	// In the trash read only; its editors still read its log.
	const editable = $derived(document !== null && canChange(document, user));
	const logReader = $derived(document !== null && canEdit(document, user));
	const archive = $derived(document ? hasArchive(document) : false);
	const inbox = $derived(
		fromInbox && inboxPlaces
			? neighbours(
					inboxPlaces.map((place) => place.id),
					id
				)
			: null
	);
	const listed = $derived(
		fromList && listPlaces
			? neighbours(
					listPlaces.map((place) => place.id),
					id
				)
			: null
	);
	// After confirming, the next document that waits for a decision; not a new one, nor one in
	// processing.
	const nextUp = $derived(fromInbox && inboxPlaces ? nextDecision(inboxPlaces, id) : null);
	// Back in the list (its way back, Esc, the back button) the focus stands on this document,
	// or, where it left the list, on the nearest of the list after it (`ListPlace`).
	$effect(() => {
		if (!id) return;
		const places = fromInbox ? inboxPlaces : fromList ? listPlaces : null;
		returnTo.rememberDocument(id, places?.map((place) => place.id) ?? []);
	});

	// An answer for a document the page has left behind, or one overtaken by a later request
	// (several events arrive at once), must not replace the current state.
	let latest = 0;
	async function load() {
		const wanted = id;
		const request = ++latest;
		try {
			const short = shortIdOf(wanted);
			if (short !== null) {
				// An assistant's link names the document by a short id: on to its whole id, as the
				// list finds it among the documents the caller reads (one, or none to show).
				const found = await unwrap(
					api.GET('/api/v1/documents', { params: { query: { ids: [short], limit: 2 } } })
				);
				if (found.items.length !== 1) throw new ApiError(404, null, null);
				if (wanted === id && request === latest) {
					const whole = `${BASE}/documents/${found.items[0].id}${page.url.search}`;
					void goto(whole, { replace: true, reset: false });
				}
				return;
			}
			const loaded = await unwrap(
				api.GET('/api/v1/documents/{id}', { params: { path: { id: wanted } } })
			);
			const params = { params: { path: { id: wanted } } };
			const [[reviewed, read], found] = await Promise.all([
				canEdit(loaded, session.user)
					? Promise.all([
							unwrap(api.GET('/api/v1/documents/{id}/review', params)),
							unwrap(api.GET('/api/v1/documents/{id}/reading', params))
						])
					: ([null, null] as const),
				// Not asked for before there is a text (in processing, or failed before it was read).
				hasText(loaded.processing) ? loadFacts(wanted) : null
			]);
			if (wanted === id && request === latest) {
				document = loaded;
				review = reviewed;
				reading = read;
				facts = found;
				problem = null;
				reportSeen(loaded);
			}
		} catch (error) {
			if (wanted === id && request === latest) {
				// A document on the screen that was only read anew (an event, a reconnect of the
				// stream) stays after a failed attempt, with what is typed into its form; the
				// failure is said, and the next event reads it again. Gone or out of reach, the
				// page says so.
				const lost = error instanceof ApiError && (error.status === 404 || error.status === 403);
				if (document?.id === wanted && !lost) reportError(error);
				else problem = error;
			}
			// Gone, though the list held it: left out once one steps on from it.
			if (error instanceof ApiError && error.status === 404) gone.add(wanted);
		}
	}

	/** The facts of the document; none while it has no text. */
	async function loadFacts(wanted: string): Promise<Facts | null> {
		try {
			return await unwrap(
				api.GET('/api/v1/documents/{id}/facts', { params: { path: { id: wanted } } })
			);
		} catch (error) {
			if (error instanceof ApiError && error.status === 409) return null;
			throw error;
		}
	}

	async function reloadFacts() {
		const wanted = id;
		try {
			const found = await loadFacts(wanted);
			if (wanted === id) facts = found;
		} catch (error) {
			reportError(error);
		}
	}

	/** Show a code where it stands: the details on `place`, every place of the code marked. */
	async function showCode(code: CodeFacts, place: CodePlace) {
		codeMarks = code.places.map((each) => ({
			key: `code:${each.page}`,
			label: code.format,
			page: each.page,
			boxes: each.boxes,
			derived: false,
			pinned: each.page === place.page
		}));
		side = 'left';
		await show({ ...view, left: 'pages' });
		// The viewer lays its pages out after it is shown.
		reveals.soon(() => viewer?.reveal(place));
	}

	async function loadInbox() {
		try {
			// Page by page up to `INBOX_PLACES_MAX`.
			const now: InboxPlace[] = [];
			const seen = new Set<string>();
			let cursor: string | null = null;
			do {
				const listed: components['schemas']['InboxPage'] = await unwrap(
					api.GET('/api/v1/inbox', {
						params: { query: { limit: INBOX_PAGE_MAX, cursor, all_users: scope.query } }
					})
				);
				// The inbox lists a document once per open question: step through it once.
				for (const item of firstEntries(listed.items, seen)) {
					now.push({ id: item.document.id, tab: item.tab });
				}
				cursor = listed.next_cursor;
			} while (cursor !== null && now.length < INBOX_PLACES_MAX);
			inboxPlaces = keepPlace(inboxPlaces ?? [], now, id);
		} catch (error) {
			reportError(error);
		}
	}

	async function loadList() {
		const source = returnTo.list;
		if (!source) return;
		const reach = scope.allUsers;
		try {
			const now = await placesOfList(source.url, source.words, reach, source.wordsOnly);
			// Every document the list held keeps its place while one steps through it (a tag of
			// its filter removed), but one found gone; another reach starts anew.
			listPlaces = keepPlaces(
				listReach === reach ? (listPlaces ?? []) : [],
				now.map((item) => ({ id: item })),
				(place) => place.id === id || !gone.has(place.id)
			);
			listReach = reach;
		} catch (error) {
			reportError(error);
		}
	}

	// Opening the view counts as seen (a read through the API does not), from anywhere: the
	// inbox, the archive, a search, a link. Seen while the document is processed does not count;
	// it is reported again when the open document turns green. Opened from the inbox, after the
	// inbox is known: the document keeps its place there.
	let reported: { id: string; green: boolean } | null = null;
	function reportSeen(loaded: Document) {
		const green = loaded.lane === 'green';
		const report = reported?.id !== loaded.id || (green && !reported.green);
		reported = { id: loaded.id, green };
		if (!report) return;
		void inboxReady
			.then(() => api.PUT('/api/v1/documents/{id}/seen', { params: { path: { id: loaded.id } } }))
			.then(({ response }) => {
				if (response.ok) void inboxSummary.refresh();
			})
			.catch(() => {
				// A failure is let go; the next opening reports it again.
			});
	}

	$effect(() => {
		void id;
		untrack(() => {
			// Another document: what was said of the one before goes, found or not, and what its
			// panes marked. The one before stays, unshown, until the next one is read (`load`).
			problem = null;
			leaving = false;
			if (document && document.id !== id) {
				marks = [];
				codeMarks = [];
				side = 'left';
				fieldQuotes = [];
				factMarks = [];
				textMarks = [];
			}
		});
	});

	$effect(() => {
		void id;
		void events.generation;
		void load();
	});

	// Again on every document opened.
	$effect(() => {
		void id;
		void events.generation;
		void scope.allUsers;
		if (fromInbox) untrack(() => (inboxReady = loadInbox()));
		if (fromList) untrack(() => void loadList());
	});

	// Again after a master data dialog saved here (a contact opened from its facts): the names
	// and the facts.
	onChange(
		() => masterDataDialogs.changed,
		() => {
			void pageLookup.load();
			void reloadFacts();
		}
	);

	// Again when an admin switches the reach.
	onChange(
		() => scope.allUsers,
		() => void pageLookup.load()
	);

	onMount(() => {
		void pageLookup.load();
		pipeline().then((value) => {
			graph = value.nodes;
			vision = value.vision;
		}, reportError);
		// A burst of events loads the document once after it.
		const reload = coalesced(() => void load());
		const reloadInbox = coalesced(() => void loadInbox());
		const reloadList = coalesced(() => void loadList());
		const stop = events.subscribe((event) => {
			if (event.document_id !== id) {
				otherDocument(event);
				return;
			}
			if (event.type === 'document.deleted') {
				// Deleted for good elsewhere: back the way the person came, as after their own
				// deletion; that one leaves by itself (`leaving`). Put in the trash, it stays,
				// read only (read anew below).
				if (leaving) return;
				leaving = true;
				toast.info(m.beam_gone());
				void leaveDocument(fromInbox);
				return;
			}
			reload();
			if (fromInbox && !NODE_EVENTS.has(event.type)) reloadInbox();
			// Saved here, it may have left the list's filter: it keeps its place there.
			if (fromList && !NODE_EVENTS.has(event.type)) reloadList();
		});
		/** Another document of the inbox or the list: a deleted one leaves both at once, also one
		 * put in the trash; one of the inbox that changed may have left it, which the inbox read
		 * anew says. */
		function otherDocument(event: DocumentEvent) {
			if (event.type === 'document.deleted' || event.type === 'document.trashed') {
				inboxPlaces = dropPlace(inboxPlaces, event.document_id);
				listPlaces = dropPlace(listPlaces, event.document_id);
			} else if (
				fromInbox &&
				!NODE_EVENTS.has(event.type) &&
				inboxPlaces?.some((place) => place.id === event.document_id)
			) {
				reloadInbox();
			}
		}
		return () => {
			stop();
			reload.cancel();
			reloadInbox.cancel();
			reloadList.cancel();
		};
	});

	// Reveals that wait for the viewer's layout end with their document: another one opened in
	// this page, or the page left (before the effects below that start them).
	const reveals = laterReveals();
	$effect(() => {
		void id;
		return reveals.drop;
	});

	/** Show a field's quote where it stands in the pane on the left. */
	function reveal(place: Place) {
		revealLeft(place);
	}

	/** Show what is marked in the pane on the left: in the text, or `place` on the pages (none:
	 * nothing to show there). On a phone the left pane takes the screen first. */
	function revealLeft(place: Place | undefined) {
		if (view.left === 'pages' && !place) return;
		const hidden = phone.current && side !== 'left';
		side = 'left';
		if (view.left === 'text') void tick().then(() => textPane?.revealMark());
		else if (place && !hidden) viewer?.reveal(place);
		// The viewer lays its pages out once it is shown.
		else if (place) reveals.soon(() => viewer?.reveal(place));
	}

	/** A pane's switch for its head; none on a phone, where the bar of four takes its place. */
	function paneSwitch(snippet: Snippet): Snippet | undefined {
		return phone.current ? undefined : snippet;
	}

	/** The pane a phone shows, by what it shows: one of the left's or the right's. Chosen deep
	 * down the one before, the new one shows from its start, below the bar. */
	function showOnPhone(next: string) {
		if ((LEFT as readonly string[]).includes(next)) {
			side = 'left';
			if (next !== view.left) void show({ ...view, left: next as Left });
		} else {
			side = 'right';
			if (next !== view.right) void show({ ...view, right: next as Right });
		}
		void tick().then(() => {
			if (panes && panes.getBoundingClientRect().top < 0) panes.scrollIntoView({ block: 'start' });
		});
	}

	// A pane once shown stays, hidden while the other one is: the form keeps what was typed,
	// the pages their zoom and place.
	const opened = new SvelteSet<Left | Right>();
	$effect(() => {
		if (tab !== 'document') return;
		untrack(() => {
			opened.add(view.left);
			opened.add(view.right);
		});
	});

	// A page a link asks for (`?page=`, a page image of the processing view): shown in the pages
	// once they are laid out, then the link forgets it.
	$effect(() => {
		const wanted = pageOf(page.url);
		if (tab !== 'document' || document?.id !== id || wanted === null) return;
		untrack(() => {
			const place: Place = { page: wanted, boxes: [] };
			reveals.soon(() => viewer?.reveal(place));
			void goto(pageHref(page.url, null), { replace: true, reset: false });
		});
	});

	/** Show `view` in the document tab; a switch, not a step back in the history. */
	function show(next: View) {
		return goto(viewHref(page.url, next), { replace: true, reset: false });
	}

	/** Mark where a fact stands; after a click, show the first place in the pane on the left. */
	function markFact(spans: Span[], scroll: boolean, label: string) {
		textMarks = spans;
		factMarks = spanMarks(spans, label);
		if (scroll && spans.length > 0) revealLeft(spans.flatMap((span) => span.locations)[0]);
	}

	/** Another document took this one's place (merged into it, or the old one of its file
	 * restored for it): on to that one. */
	function replaced(target: string) {
		leaving = true;
		void goto(documentHref(target), { replace: true });
	}

	async function confirmed(next: string | null) {
		// It leaves the inbox's places at once, whatever the next list says.
		const left = id;
		inboxPlaces = dropPlace(inboxPlaces, left);
		await goto(next ? inboxDocument(next) : `${BASE}/inbox`);
	}

	const tabs: { tab: Tab; label: () => string }[] = [
		{ tab: 'document', label: m.tab_document },
		{ tab: 'properties', label: m.tab_properties },
		{ tab: 'processing', label: m.tab_processing }
	];
	// 1 to 3 to the tabs; E into the form, in the document tab (`lib/shortcuts.ts`).
	async function keydown(event: KeyboardEvent) {
		if (document?.id !== id) return;
		const at = shortcutWay(event, SHORTCUTS.documentTabs);
		if (at >= 0) {
			event.preventDefault();
			void goto(tabHref(page.url, tabs[at].tab));
			return;
		}
		if (!editable || !isShortcut(event, SHORTCUTS.documentEdit)) return;
		event.preventDefault();
		// `viewHref` leads into the document tab too.
		if (phone.current && tab === 'document') showOnPhone('form');
		else await show({ ...view, right: 'form' });
		await tick();
		panes
			?.querySelector<HTMLElement>(
				'form :is(input, textarea, button[role="combobox"]):not([disabled])'
			)
			?.focus();
	}

	const attention = $derived(
		document?.processing.nodes.some(
			(state) => state.outcome === 'uncertain' || state.outcome === 'failed'
		) ?? false
	);
	const notFound = $derived(problem instanceof ApiError && problem.status === 404);
	// The text recognition made the document red or yellow: reading it with the vision model is
	// advised, and offered right here.
	const advice = $derived(
		document && editable && visionAvailable(vision, graph, document.processing)
			? adviceText(reading)
			: null
	);
</script>

<svelte:head>
	<title>{document?.id === id ? document.title : m.nav_documents()} · {m.app_name()}</title>
</svelte:head>

<svelte:window onkeydown={keydown} />

<!-- From the desktop width on the view fills the window; only its cards scroll. -->
<div class="flex flex-col gap-4 lg:h-full lg:min-h-0" data-wide>
	{#if problem || document?.id !== id}
		<!-- While it loads or when it cannot, the way back and a title stay (one page title on every
		page, web/DESIGN.md "Headings"). -->
		<div class="flex min-h-9 items-center gap-3">
			<DocumentBackLink inbox={Boolean(inbox)} />
			<DocumentPlace {inbox} list={listed} />
		</div>
		<PageTitle>{m.document_generic()}</PageTitle>
	{/if}
	{#if problem}
		<LoadProblem
			problem={notFound ? m.document_not_found() : describeError(problem)}
			onretry={notFound ? undefined : load}
		/>
	{:else if document?.id !== id}
		<Loading />
	{:else}
		<DocumentHeader
			bind:this={header}
			{document}
			{lookup}
			{graph}
			{archive}
			{inbox}
			list={listed}
			{vision}
			{reading}
			onchanged={load}
			onleave={() => (leaving = true)}
			onmerged={replaced}
		/>

		{#if advice}
			<!-- Icon, text and button from the top, the text and the icon half a button's height
			     down: on one line all three in the middle, wrapped the icon at the first line and
			     the button below. The button is the plain primary one, as in every alert. -->
			<Alert.Root
				variant="tip"
				role="status"
				class="flex flex-wrap items-start gap-x-2 gap-y-2 *:[svg]:translate-y-2"
			>
				<Alert.Description class="min-w-0 flex-1 py-1.5">{advice}</Alert.Description>
				<Button size="sm" onclick={() => header?.startVision()}>{m.vision_read()}</Button>
			</Alert.Root>
		{/if}

		<TabBar
			label={m.tabs_label()}
			tabs={tabs.map((entry, index) => ({
				key: entry.tab,
				href: tabHref(page.url, entry.tab),
				label: entry.label(),
				marker: entry.tab === 'processing' && attention ? m.tab_processing_attention() : undefined,
				shortcut: oneWay(SHORTCUTS.documentTabs, index)
			}))}
			current={tab}
		/>

		{#if tab === 'document' && phone.current}
			<!-- On a phone one pane at a time: the four in one bar, which stays
			     below the head while the pages scroll by; the way back to the top beside them. -->
			<div class="sticky top-16 z-30 -my-2 bg-background py-2">
				<Segmented
					equal
					class="w-full"
					label={m.view_pane()}
					value={side === 'left' ? view.left : view.right}
					options={[
						{ value: 'pages', label: m.view_pages() },
						{ value: 'text', label: m.view_text() },
						{ value: 'form', label: m.view_form() },
						{ value: 'facts', label: m.view_facts() }
					]}
					onchange={showOnPhone}
				/>
			</div>
			{#if side === 'left'}<ToTop current={leftAt.current} total={leftAt.total} />{/if}
		{/if}

		{#if tab === 'document'}
			{#snippet leftSwitch()}
				<Segmented
					size="sm"
					names="@xl"
					label={m.view_left()}
					value={view.left}
					options={[
						{ value: 'pages', label: m.view_pages(), icon: File },
						{ value: 'text', label: m.view_text(), icon: TextAlignStart }
					]}
					onchange={(next) => show({ ...view, left: next as Left })}
				/>
			{/snippet}
			{#snippet rightSwitch()}
				<Segmented
					size="sm"
					names="wide"
					label={m.view_right()}
					value={view.right}
					options={[
						{ value: 'form', label: m.view_form(), icon: SquarePen },
						{ value: 'facts', label: m.view_facts(), icon: ListChecks }
					]}
					onchange={(next) => show({ ...view, right: next as Right })}
				/>
			{/snippet}
			<!-- `scroll-mt`: below the head and the bar of four, when a phone shows a pane from its start. -->
			<div
				bind:this={panes}
				class="grid scroll-mt-32 grid-cols-[minmax(0,1fr)] gap-6 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_28rem] lg:grid-rows-[minmax(0,1fr)]"
			>
				<div
					class="flex min-h-[32rem] flex-col lg:min-h-0"
					hidden={phone.current && side !== 'left'}
				>
					{#if view.left === 'pages' || opened.has('pages')}
						<div class="flex min-h-0 flex-1 flex-col" hidden={view.left !== 'pages'}>
							<DocumentPages
								bind:this={viewer}
								{document}
								label={document.title}
								marks={[...(view.right === 'form' ? marks : factMarks), ...codeMarks]}
								end={paneSwitch(leftSwitch)}
								onpage={(current, total) => (pagesAt = { current, total })}
							/>
						</div>
					{/if}
					{#if view.left === 'text' || opened.has('text')}
						<div class="flex min-h-0 flex-1 flex-col" hidden={view.left !== 'text'}>
							<DocumentText
								bind:this={textPane}
								documentId={id}
								vision={reading?.vision ?? false}
								hasText={hasText(document.processing)}
								marks={view.right === 'facts' ? textMarks : []}
								quotes={view.right === 'form' ? fieldQuotes : []}
								end={paneSwitch(leftSwitch)}
								onpage={(current, total) => (textAt = { current, total })}
							/>
						</div>
					{/if}
				</div>
				<div
					class="flex min-h-[32rem] flex-col lg:min-h-0"
					hidden={phone.current && side !== 'right'}
				>
					{#if view.right === 'facts' || opened.has('facts')}
						<div class="flex min-h-0 flex-1 flex-col" hidden={view.right !== 'facts'}>
							<DocumentFacts
								{facts}
								documentId={id}
								documentTitle={document.title}
								{lookup}
								topicId={document.topic_id}
								admin={session.isAdmin}
								onmark={markFact}
								onshowcode={showCode}
								onchanged={reloadFacts}
								end={paneSwitch(rightSwitch)}
								mail={document.channel === 'mail'}
							/>
						</div>
					{/if}
					{#if view.right === 'form' || opened.has('form')}
						<div class="flex min-h-0 flex-1 flex-col" hidden={view.right !== 'form'}>
							{#if lookup}
								{#key id}
									<DocumentForm
										{document}
										{lookup}
										{review}
										{editable}
										next={nextUp}
										onsaved={(updated) => {
											if (updated.id === id) document = updated;
										}}
										onenabled={() => void pageLookup.load()}
										onconfirmed={confirmed}
										onmarks={(next) => (marks = next)}
										onquotes={(next) => (fieldQuotes = next)}
										factCounts={facts ? factCounts(facts) : null}
										factsHref={viewHref(page.url, { ...view, right: 'facts' })}
										onmove={() => header?.startMove()}
										onleave={() => {
											leaving = true;
											void leaveDocument(fromInbox);
										}}
										onreplaced={replaced}
										onreveal={reveal}
										end={paneSwitch(rightSwitch)}
									/>
								{/key}
							{:else}
								<Loading />
							{/if}
						</div>
					{/if}
				</div>
			</div>
		{:else if tab === 'properties'}
			<KeepingCard {document} {lookup} {editable} onchanged={load} />
			<DocumentFiles
				documentId={id}
				document={document ?? undefined}
				title={document?.title}
				{lookup}
				{editable}
				onchanged={load}
			/>
		{:else if tab === 'processing'}
			<div class="lg:min-h-0 lg:flex-1">
				<DocumentProcessing
					{document}
					{graph}
					manageable={logReader}
					{lookup}
					{reading}
					onreprocess={() => header?.startReprocess()}
				/>
			</div>
		{/if}
	{/if}
</div>
