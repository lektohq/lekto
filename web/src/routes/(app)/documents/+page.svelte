<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes-documents.md`.
	import { PAGES, documentHref } from '#lib/addresses.ts';
	import { Chosen } from '#lib/chosen.svelte.ts';
	import { scrollBehavior } from '#lib/motion.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import LayoutGrid from '@lucide/svelte/icons/layout-grid';
	import PanelLeftClose from '@lucide/svelte/icons/panel-left-close';
	import PanelLeftOpen from '@lucide/svelte/icons/panel-left-open';
	import Pencil from '@lucide/svelte/icons/pencil';
	import List from '@lucide/svelte/icons/list';
	import Waypoints from '@lucide/svelte/icons/waypoints';
	import StreamView from '#lib/components/documents/StreamView.svelte';
	import Info from '@lucide/svelte/icons/info';
	import X from '@lucide/svelte/icons/x';
	import { onDestroy, onMount, tick, untrack } from 'svelte';
	import { SvelteMap } from 'svelte/reactivity';
	import { toast } from 'svelte-sonner';
	import { afterNavigate, beforeNavigate, goto } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { keepClear } from '#lib/clear-room.svelte.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Mark from '#lib/components/Mark.svelte';
	import ActiveFilters from '#lib/components/ActiveFilters.svelte';
	import DocumentCard from '#lib/components/DocumentCard.svelte';
	import DocumentRow from '#lib/components/DocumentRow.svelte';
	import BulkSkipped from '#lib/components/BulkSkipped.svelte';
	import DocumentsBulkBar from '#lib/components/DocumentsBulkBar.svelte';
	import { countTypes, hitTypes, type TypeCount } from '#lib/components/BulkFieldDialog.svelte';
	import PageEditor from '#lib/components/document/PageEditorOnDemand.svelte';
	import { mergeBlocked, type Mergeable } from '#lib/merge.ts';
	import { BulkRun, type BulkOperation, type BulkSelection } from '#lib/bulk.svelte.ts';
	import { MAX_DOCUMENTS, MAX_HITS } from '#lib/bulk.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { desktop, wideDesktop } from '#lib/desktop.svelte.ts';
	import { offerPageSearch } from '#lib/page-search.ts';
	import { aside, HEADER, type Aside } from '#lib/sticky-head.ts';
	import { SELECTION_TOP } from '#lib/components/SelectionBar.svelte';
	import GroupTitle from '#lib/components/documents/GroupTitle.svelte';
	import { sumLine, sumText, sumsOf, summedFields, type FieldSum } from '#lib/sums.ts';
	import FilterPanel from '#lib/components/FilterPanel.svelte';
	import InboxMark from '#lib/components/InboxMark.svelte';
	import LensChanges from '#lib/components/LensChanges.svelte';
	import type { LensDraft } from '#lib/components/LensEditor.svelte';
	import LensOrder from '#lib/components/LensOrder.svelte';
	import Lenses from '#lib/components/Lenses.svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import type { PresetWay } from '#lib/components/presets/PresetImportDialog.svelte';
	import PresetImportDialog from '#lib/components/presets/PresetImportOnDemand.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import SortMenu from '#lib/components/SortMenu.svelte';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.ts';
	import { coalesced } from '#lib/coalesce.ts';
	import { without } from '#lib/entries.ts';
	import { entryState } from '#lib/entry-state.ts';
	import { replaceEntry } from '#lib/history-state.ts';
	import { describeError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { listRefresh } from '#lib/list-events.ts';
	import {
		NO_FILTERS,
		apiQuery,
		isFiltered,
		parseFilters,
		writeFilters,
		type Filters
	} from '#lib/filters.ts';
	import { filterChips } from '#lib/filter-chips.ts';
	import { dropChanges } from '#lib/filter-conditions.svelte.ts';
	import { NO_LOOKUP } from '#lib/masterdata.svelte.ts';
	import { searchPlaces } from '#lib/header-search.ts';
	import { isShortcut } from '#lib/key-shortcut.ts';
	import { listKeys } from '#lib/list-keys.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { cardLines } from '#lib/card-fields.ts';
	import { groupDocuments } from '#lib/grouping.ts';
	import { latest } from '#lib/latest.ts';
	import {
		learnLensFacts,
		lensCount,
		lensDiffers,
		lensFilter,
		lensReady,
		lensUnreadable,
		lensParams,
		type Lens,
		type LensSort
	} from '#lib/lenses.ts';
	import {
		FIELD_SORTS,
		LIST_SORTS,
		SEARCH_SORTS,
		filtersCollapsed,
		isFieldSort,
		rememberFilters,
		rememberFiltersCollapsed,
		rememberSort,
		rememberLayout,
		rememberedFilters,
		rememberedLayout,
		LAYOUT_LABELS,
		LAYOUTS,
		sortFieldOf,
		sortLabel,
		sortShort,
		sortOf,
		type ListSort,
		type Sort,
		type FieldSort,
		type Layout
	} from '#lib/listing.ts';
	import { PageLookup } from '#lib/lookup.svelte.ts';
	import { openLens } from '#lib/open-lens.svelte.ts';
	import { ListPlace, type Place } from '#lib/list-place.svelte.ts';
	import { Pager } from '#lib/paging.svelte.ts';
	import { rememberedPageSize } from '#lib/page-size.ts';
	import { pageHref, pageOf } from '#lib/pagination.ts';
	import Pagination from '#lib/components/Pagination.svelte';
	import { reasonText } from '#lib/reasons.ts';
	import { SearchNote } from '#lib/search-note.svelte.ts';
	import { meaningSearch, warmSearch } from '#lib/meaning-search.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { scope } from '#lib/scope.svelte.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { canChange } from '#lib/permissions.ts';
	import DocumentRowMenu from '#lib/components/DocumentRowMenu.svelte';
	import { stillHere } from '#lib/still-here.ts';
	import { cn } from '#lib/utils.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import { returnTo } from '#lib/return-to.svelte.ts';
	import { Round } from '#lib/round.ts';
	import { entryWords, gotoSearching } from '#lib/words.ts';
	import { selectionOf } from '#lib/selection.ts';
	import { visibleSections } from '#lib/sections.ts';
	import PageTitle from '#lib/components/page/PageTitle.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import SelectionMode from '#lib/components/SelectionMode.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import PhoneSheet from '#lib/components/PhoneSheet.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import Upload from '@lucide/svelte/icons/upload';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';

	// The documents (the archive): listed (newest document date first) or, with words in `q`,
	// searched (by relevance), with the same filters; sorted as chosen, as a grid or a list, by
	// month under headings while sorted by a date. The URL holds the words, the filters and the
	// sort; grid or list and the last sort are remembered, and so are the filters: they apply
	// when the page is opened without any, see `onMount`. No lanes here: a document that stands
	// open in the inbox says so, with a link. Documents are uploaded in the inbox.
	type Document = components['schemas']['ListedDocument'];
	type Segment = components['schemas']['SnippetSegment'];
	type Item = { document: Document; snippet: Segment[] };
	type Facets = components['schemas']['DocumentFacetsOut'];

	const params = $derived(new URLSearchParams(page.url.search));
	const filters = $derived(parseFilters(params));
	// The user's lenses; the open one is in the URL (`lens`).
	let lenses = $state<Lens[]>([]);
	let lensesRead = $state(false);
	const lens = $derived(lenses.find((entry) => entry.id === params.get('lens')) ?? null);
	// The words of the search live in the history entry, never in the URL (`lib/words.ts`); a
	// plain link to a lens opens it with the lens's words.
	const query = $derived(entryWords() ?? lens?.query?.trim() ?? '');
	const searching = $derived(query !== '');
	// An address names a lens the page has not read yet: its words and its layout are not known.
	const lensAwaited = $derived(!lensesRead && params.has('lens'));
	const wordsAwaited = $derived(lensAwaited && entryWords() === undefined);
	// The documents a link selected (an assistant's, `?ids=`); words search everything.
	const selected = $derived(searching ? [] : selectionOf(params));
	// Where the entry holds no words, those of its lens search, and it may get or lose them later:
	// its hits keep a sort of their own.
	const sortKey = $derived(searching && entryWords() === undefined ? 'hitsSort' : 'sort');
	const sort = $derived(sortOf(params, searching, entryState()[sortKey]));
	// An address without a sort shows the one chosen last. The history entry keeps the one it
	// showed, as it keeps the words: "back" finds each list as it was, however one sorted since.
	const unnamedSort = $derived(params.get('sort') === sort ? undefined : sort);
	function keepSort() {
		if (unnamedSort && entryState()[sortKey] !== unnamedSort) replaceEntry(sortKey, unnamedSort);
	}
	// Opened without filters, words or a lens: the filters this browser last set apply, in the URL
	// as if the link had brought them (`onMount`). A link's own filters, its words and a lens go
	// first; whoever comes back to a list finds it as it was; within the page (a chip removed, "All
	// documents" from a lens) nothing applies.
	const remembered = filtersToApply();
	function filtersToApply(): Filters | null {
		const comesBack = navigating.type === 'popstate' || entryState().place !== undefined;
		const plain = !isFiltered(filters) && !searching && selected.length === 0;
		if (comesBack || !plain || params.has('lens')) return null;
		return rememberedFilters(session.user?.id);
	}
	// They are on their way into the address, with the sort: a change of the entry now would end
	// that navigation (`replaceEntry`).
	let restoring = $state(remembered !== null);
	afterNavigate(() => {
		if (!restoring) keepSort();
	});
	// Until then, and until the lens of the address is read, the page does not know what it lists.
	const waiting = $derived(restoring || lensAwaited);
	const sortField = $derived(sortFieldOf(params, searching));
	// The search field follows the URL (back button, links) until the user types.
	let text = $derived(query);
	let layout = $state<Layout>(rememberedLayout());
	// A link may ask for a layout (`layout=stream`: the stream of a contact).
	const asked = $derived(LAYOUTS.find((value) => value === params.get('layout')) ?? null);
	// "Back" from a document returns to the list as it is now (`returnTo`).
	$effect(() =>
		returnTo.rememberDocuments(page.url, {
			words: query,
			wordsOnly: searchNote.ratio(query) === 0,
			sort: unnamedSort
		})
	);

	$effect(() => {
		if (asked) layout = asked;
	});
	// The stream shows the filters' documents in lanes; a search by words lists its hits.
	const LAYOUT_ICONS: Record<Layout, typeof List> = {
		grid: LayoutGrid,
		list: List,
		stream: Waypoints
	};
	const streaming = $derived(layout === 'stream' && !searching);
	// Counts the events that change documents: the stream loads again.
	let streamVersion = $state(0);
	// The names the filters and the documents show.
	const pageLookup = new PageLookup();
	const lookup = $derived(pageLookup.value);
	const lookupError = $derived(pageLookup.problem);
	// How many documents each value of the filters holds; the words of a search aside.
	let facets = $state<Facets | null>(null);
	let filtersOpen = $state(false);
	// On a desktop the filters stand beside the list, unless collapsed (remembered); then the
	// lenses stand as chips above the list, as on a phone.
	let collapsed = $state(filtersCollapsed());
	const asideId = $props.id();
	function toggleFilters() {
		collapsed = !collapsed;
		rememberFiltersCollapsed(collapsed);
	}
	// The key F (web/DESIGN.md, "Filter bar"): with the filters collapsed on a desktop it opens
	// them and goes into their search, where it would do nothing else (`isShortcut`); beside the
	// list the search takes it itself.
	async function filterKey(event: KeyboardEvent) {
		if (!desktop.current || !collapsed || !isShortcut(event, SHORTCUTS.filters)) return;
		event.preventDefault();
		toggleFilters();
		await tick();
		asidePanel?.focusSearch();
	}
	// The filter bar beside the list, once it stands there.
	let asidePanel = $state<FilterPanel | null>(null);
	// The editor of a lens: a new one (null) from the page as it stands, or the open one.
	let editorOpen = $state(false);
	let editing = $state<Lens | null>(null);
	let ordering = $state(false);
	// Lenses of a preset (web/DESIGN.md, "Presets"): from the lenses' "+".
	let importing = $state(false);
	let importWay = $state<PresetWay>('catalog');
	const draft = $derived<LensDraft>({
		filter: lensFilter(filters),
		conditionsRef: filters.conditions,
		ready: lensReady(filters),
		unreadable: lensUnreadable(filters),
		query: query || null,
		sort: params.has('sort') ? (sort as LensSort) : null,
		sortField,
		layout
	});

	// The page differs from the open lens: keep it there, as a new lens, or go back.
	const changed = $derived(lens !== null && lensDiffers(lens, params, query, serverDay.today()));
	// Who went on to another list before a lens was saved stays there.
	const here = stillHere(() => keyOfList(params, query, sort));
	let keeping = $state(false);

	async function keep() {
		// The conditions go into the lens as written: not before they are known.
		if (!lens || !draft.ready) return;
		const still = here();
		keeping = true;
		try {
			const kept = await unwrap(
				api.PATCH('/api/v1/lenses/{id}', {
					params: { path: { id: lens.id } },
					body: {
						filter: draft.filter,
						query: draft.query,
						sort: draft.sort,
						sort_field_id: draft.sortField
					}
				})
			);
			toast.success(m.lens_saved({ name: kept.name }));
			await loadLenses();
			// As the lens keeps it (a fact's value normalised): the page no longer differs.
			if (still()) void go(lensParams(kept, serverDay.today()), kept.query ?? '');
		} catch (error) {
			toast.error(describeError(error));
		} finally {
			keeping = false;
		}
	}

	let atEdited = here();
	function edit(target: Lens | null) {
		editing = target;
		atEdited = here();
		editorOpen = true;
		// Its preview shows a card of the list, which waits while the stream stands.
		if (streaming) void list.go(pageNumber);
	}

	async function saved(saved: Lens, created: boolean) {
		await loadLenses();
		if (!atEdited()) return;
		if (created) {
			void go(lensParams(saved, serverDay.today()), saved.query ?? '');
			return;
		}
		// The page takes the lens's sort and layout; its filters stay as they stand.
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		const next = new URLSearchParams(page.url.search);
		if (saved.sort) next.set('sort', saved.sort);
		else next.delete('sort');
		if (saved.sort_field_id) next.set('sort_field', saved.sort_field_id);
		else next.delete('sort_field');
		// The facts as the lens keeps them (their values normalised), so the page is the lens.
		next.delete('fact');
		for (const fact of lensParams(saved, serverDay.today()).getAll('fact'))
			next.append('fact', fact);
		layout = saved.layout;
		void go(next);
	}

	function deleted(id: string) {
		lenses = without(lenses, id);
		focusAfterDelete(); // the page's title says what it shows now
		void loadLenses();
		if (params.get('lens') === id) void go(new URLSearchParams(), '');
	}

	// The header's search names the open lens.
	$effect(() => {
		openLens.name = lens?.name ?? null;
		openLens.query = lens?.query ?? null;
		return () => {
			openLens.name = null;
			openLens.query = null;
		};
	});

	// Opening a lens shows its layout, without remembering it.
	let shownLens: string | null = null;
	function takeLayout() {
		if (lens && lens.id !== shownLens) layout = lens.layout;
		shownLens = lens?.id ?? null;
	}
	$effect(takeLayout);
	// The chips above the list stand while values are chosen and the filter bar does not stand
	// beside the list (a desktop, not collapsed).
	const barBeside = $derived(desktop.current && !collapsed);
	const chipsAbove = $derived(isFiltered(filters) && !barBeside);
	// How many values are chosen: as many as their chips.
	const activeFilters = $derived(filterChips(filters, lookup ?? NO_LOOKUP, lenses).length);

	// Numbers are asked for once in a round, whoever shows them: a count for the list, "all
	// documents" and a lens, the facets for the filters and the years of the archive. A round
	// begins with each list and page one goes to, and when an event or an action may have changed
	// them.
	const round = new Round();
	const countOf = (query: ReturnType<typeof listQuery>) =>
		round.once(['count', query], () =>
			unwrap(api.GET('/api/v1/documents/count', { params: { query } }))
		);
	const facetsOf = (query: ReturnType<typeof listQuery>) =>
		round.once(['facets', query], () =>
			unwrap(api.GET('/api/v1/documents/facets', { params: { query } }))
		);

	const beginLenses = latest();
	async function loadLenses() {
		const current = beginLenses();
		try {
			const found = await learnLensFacts(unwrap(api.GET('/api/v1/lenses')));
			if (!current() || gone) return;
			lenses = found;
			// Before the page stands in another one, which would read its documents for nothing.
			takeLayout();
			lensesRead = true;
		} catch {
			if (!current() || gone) return;
			// Without lenses the documents stand as ever.
			lenses = [];
			lensesRead = true;
		}
		// Whether a lens searches shows only now. Not once the person goes on: that would end their
		// navigation, or change the entry of the next page.
		if (lens && !navigating.to) keepSort();
		void loadLensCounts();
	}

	// How many documents each lens shows, beside its name, and how many lie in the trash
	// (`trash`); one that cannot be counted shows none.
	let lensCounts = $state<Record<string, number>>({});
	const beginLensCounts = latest();
	async function loadLensCounts() {
		const current = beginLensCounts();
		const counted = await Promise.all([
			...[null, ...lenses].map(async (entry) => {
				try {
					const count = await lensCount(entry, serverDay.today(), scope.allUsers, countOf);
					return [entry?.id ?? 'all', count] as const;
				} catch {
					return null;
				}
			}),
			trashCount()
		]);
		if (current()) {
			lensCounts = Object.fromEntries(counted.filter((item) => item !== null));
		}
	}

	async function trashCount() {
		try {
			const counted = await unwrap(
				api.GET('/api/v1/documents/trash/count', { params: { query: { all_users: scope.query } } })
			);
			return ['trash', counted.total] as const;
		} catch {
			return null;
		}
	}

	// The years of the whole archive (as far as the scope reaches), whatever else is chosen: the
	// axis of the period spans them (web/DESIGN.md, "Filter bar"), while the facets name only the
	// years of the choice. The facets without a filter, asked again when the documents change.
	let archiveYears = $state<number[]>([]);
	const beginArchive = latest();
	async function loadArchive() {
		const current = beginArchive();
		try {
			const found = await facetsOf(apiQuery(NO_FILTERS, scope.allUsers));
			if (current()) archiveYears = found.years.map((year) => year.year);
		} catch {
			// The axis then spans the years of the choice.
		}
	}

	// Bumped whenever the numbers are asked for again; the sums follow it (see `loadSums`).
	let sumsVersion = $state(0);
	// An answer overtaken by a later request (the filters changed meanwhile) is dropped.
	const beginFacets = latest();
	async function loadFacets() {
		const current = beginFacets();
		const query = listQuery();
		try {
			untrack(() => (sumsVersion += 1));
			const found = await facetsOf(query);
			if (current()) facets = found;
		} catch {
			// The list stands without counts; it says what went wrong itself.
			if (current()) facets = null;
		}
	}

	// How the search searched: by words alone and why, the meaning still being made or ready;
	// nothing of it where the installation has no search by meaning.
	const searchNote = new SearchNote();
	let meaning = $state(false);
	/** How many documents an answer counted. */
	interface Tally {
		/** Of which: as `asking` was then. */
		of: string;
		total: number;
		/** What the words of a search found, where the meaning took part: the meaning ranks every
		 * document, so the hits beyond are "similar ones by meaning", not a count of hits. */
		words: number | null;
		/** The total of a search is a lower bound, and so is that of its words: with a filter the
		 * index does not hold, it has more hits than the search checks. No action takes all of them
		 * then. */
		atLeast: boolean;
	}
	// The numbers of the last answer count for the documents it was asked for, and for no others:
	// not as the hits of a search still on its way.
	let lastTally = $state.raw<Tally | null>(null);
	const asking = $derived(JSON.stringify([documentsOf(params, query), scope.allUsers]));
	const tally = $derived(lastTally?.of === asking ? lastTally : null);

	// One page of documents at a time, 50 to a page or as chosen and remembered (25, 50, 100);
	// the page stands in the link (`?page=`). The list counts its documents as the filters do; a
	// search estimates its hits. Of an answer that a later request overtook nothing is taken.
	const newest = latest();
	const list = new Pager<Item>(async (offset, limit) => {
		const [current, of] = [newest(), asking];
		const base = apiQuery(filters, scope.allUsers);
		if (searching) {
			const words = query;
			const data = await unwrap(
				api.POST('/api/v1/documents/search', {
					params: {
						query: {
							...base,
							// A search never sorts by a field (`sortOf`).
							sort: sort as Exclude<Sort, FieldSort>,
							offset,
							limit,
							semantic_ratio: searchNote.ratio(words)
						}
					},
					body: { q: words }
				})
			);
			const total = data.estimated_total;
			if (current()) {
				searchNote.answered(words, data);
				lastTally = {
					of,
					total,
					words: data.mode === 'hybrid' ? data.word_total : null,
					atLeast: data.total_at_least
				};
			}
			const items = data.items.map((hit) => ({ document: hit.document, snippet: hit.snippet }));
			return { items, total };
		}
		const listed = listQuery();
		const [data, { total }] = await Promise.all([
			unwrap(
				api.GET('/api/v1/documents', {
					params: {
						query: {
							...listed,
							sort: sort as ListSort,
							sort_field_id: sortField ?? undefined,
							offset,
							limit
						}
					}
				})
			),
			countOf(listed)
		]);
		if (current()) lastTally = { of, total, words: null, atLeast: false };
		return { items: data.items.map((document) => ({ document, snippet: [] })), total };
	}, rememberedPageSize('documents'));

	const pageNumber = $derived(pageOf(page.url.searchParams));

	/** Show another page: a new entry in the history, from the top of the page (`replace`:
	 * neither, the list changed). */
	function goToPage(next: number, replace = false): Promise<void> {
		const entry = { sort: unnamedSort, replace, reset: !replace };
		return gotoSearching(pageHref(page.url, next), query, entry);
	}

	/** Show `size` documents per page, on the page that holds the first one shown so far; that
	 * page goes into the link (`replace`: the list did not change). */
	async function resize(size: number) {
		await list.resize(size);
		if (list.page !== pageNumber) await goToPage(list.page, true);
	}

	// How many documents the filters leave: estimated while searching, unknown until then.
	const shownCount = $derived((searching ? tally : facets)?.total ?? null);

	// Documents chosen for an action on many (web/DESIGN.md, "Choosing many"), in the selection
	// mode the button beside the sort turns on: by id across the pages, or every hit of the
	// search and filters (`allHits`). What the list shows changing lets go of them; the mode stays
	// until the person ends it.
	let selecting = $state(false);
	const chosen = new Chosen();
	let allHits = $state(false);
	const pageIds = $derived(list.items.map((item) => item.document.id));
	const isChosen = (id: string) => allHits || chosen.has(id);
	const hits = $derived(tally && (searching ? Math.min(tally.total, MAX_HITS) : tally.total));
	const chosenCount = $derived(allHits ? (hits ?? 0) : chosen.size);
	const beyondPage = $derived(!allHits && hits !== null && hits > pageIds.length);

	function choose(id: string, on: boolean) {
		if (allHits) {
			// One taken out of all: the page stays chosen, the rest of the hits not.
			allHits = false;
			chosen.clear();
			chosen.addAll(pageIds.filter((item) => item !== id));
			return;
		}
		chosen.turn(id, on);
	}

	function choosePage() {
		if (!allHits) chosen.addAll(pageIds);
	}

	function letGo() {
		chosen.clear();
		allHits = false;
	}

	function endSelecting() {
		selecting = false;
		letGo();
	}

	/** The document in the Beam, paging through the documents of this page; from a search, with
	 * where its words stand. */
	function view(id: string) {
		const ids = list.items.map((item) => item.document.id);
		const source = searching ? { kind: 'search' as const, words: query } : undefined;
		openBeam(ids, id, lens?.name ?? m.nav_documents(), {
			origin: 'list',
			...(source && { source })
		});
	}

	// J, K, Shift+Enter and X through the list (`lib/list-keys.ts`); X turns on the selection mode.
	let listElement = $state<HTMLElement | null>(null);
	const listKey = listKeys({
		list: () => listElement,
		open: (id) => void goto(documentHref(id, 'list')),
		choose: (id) => {
			selecting = true;
			choose(id, !isChosen(id));
		}
	});

	function keydown(event: KeyboardEvent) {
		void filterKey(event);
		void listKey(event);
	}

	// What the action started last takes every hit of (as `asking` was); null: documents by id.
	let takenFrom: string | null = null;

	function selection(): BulkSelection {
		takenFrom = allHits ? asking : null;
		if (!allHits) return { ids: [...chosen], query: {} };
		return { ids: null, query: listQuery(), words: searching ? query : undefined };
	}

	/** The query of the list: its filters, and the documents a link selected. */
	function listQuery() {
		const base = apiQuery(filters, scope.allUsers);
		return selected.length > 0 ? { ...base, ids: selected } : base;
	}

	// Merging the chosen documents (web/DESIGN.md, "Page stack"): "PDF bearbeiten" with the
	// pages of all of them in the order they were chosen, the first the one edited. The page keeps
	// every document it has shown: one chosen on another page is known here.
	const seen = new SvelteMap<string, Document>();
	$effect(() => {
		for (const item of list.items) seen.set(item.document.id, item.document);
	});
	const chosenDocuments: Document[] = $derived(
		[...chosen].flatMap((id) => {
			const known = list.items.find((item) => item.document.id === id)?.document ?? seen.get(id);
			return known ? [known] : [];
		})
	);
	// The types of the chosen documents for "Feld setzen": of every hit from the facets (none
	// while words search, as the facets count nothing then), else of those the page has shown.
	const chosenTypes: TypeCount[] | null = $derived(
		allHits
			? searching || !facets
				? null
				: hitTypes(facets.document_types, filters)
			: chosenDocuments.length === chosen.size
				? countTypes(chosenDocuments.map((document) => document.document_type_id ?? null))
				: null
	);
	const merge = $derived({
		blocked: mergeBlocked(chosenDocuments, chosenCount, allHits, session.user),
		start: startMerge
	});
	let merging = $state<{ document: Mergeable; others: Mergeable[] } | null>(null);
	let mergeOpen = $state(false);

	function startMerge() {
		const [document, ...others] = chosenDocuments;
		merging = { document, others };
		mergeOpen = true;
	}

	function merged() {
		letGo();
		refreshAll();
	}

	// The action on the choice, followed by the page until it ends, whichever bar shows it.
	// Then what it took is let go of: the documents by id, or with every hit all that is chosen
	// in that list. What was chosen beside them while it ran stays.
	const bulk = new BulkRun({
		onended: (taken) => {
			if (taken) chosen.drop(taken);
			else if (takenFrom === asking) letGo();
		},
		onchanged: refreshAll,
		ondetails: (operation) => (skipped = operation)
	});
	// The action whose skipped documents are shown ("Details").
	let skipped = $state<BulkOperation | null>(null);
	onDestroy(() => bulk.stop());
	// The bar shows from the start of the mode, and while an action runs; not in the stream.
	const showBar = $derived((selecting || bulk.busy) && !streaming);

	// While a search waits for its first page, the hint says when it takes long.
	$effect(() => searchNote.waiting(meaning && searching && list.loading && !tally));
	// The index is not reachable: the list without words still works.
	const indexDown = $derived(
		list.error instanceof ApiError &&
			list.error.problem?.reason?.code === 'search_index_unavailable'
	);
	const note = $derived(meaning && searching ? searchNote.about(query) : null);

	/** Which documents an address and the words show, in no order: not its sort, its page nor its
	 * layout. */
	function documentsOf(params: URLSearchParams, words: string): string {
		const beside = ['page', 'layout', 'sort', 'sort_field'];
		return JSON.stringify([[...params].filter(([name]) => !beside.includes(name)), words]);
	}

	/** Which list they show: its documents in the sort that holds there, with the one the history
	 * entry `kept`. */
	function keyOfList(params: URLSearchParams, words: string, kept?: string): string {
		const order = [sortOf(params, words !== '', kept), sortFieldOf(params, words !== '')];
		return JSON.stringify([documentsOf(params, words), order]);
	}

	// Another list (words, filters, sort) loads at the page of its address: the first (`go`), or
	// after "back" the one it was left at. It lets go of the choice; another page of the same list
	// only loads that page. The reach stands in no address: another one starts at the first page.
	// While the stream stands instead of the list, the list waits, and loads once it is back.
	let shown: { key: string; allUsers: boolean; listed: boolean } | null = null;
	$effect(() => {
		if (waiting) return;
		const key = keyOfList(params, query, sort);
		const now = { key, allUsers: scope.allUsers, listed: !streaming };
		const wanted = pageNumber;
		const before = shown;
		shown = now;
		const otherReach = before !== null && before.allUsers !== now.allUsers;
		const same = before?.key === now.key && !otherReach;
		if (before && !same) letGo();
		// Not tracked: the pager's own state (its page, its size) is read while it loads.
		untrack(() => {
			// The same list on the same page: the link took the page the pager is on, after a resize.
			const there = same && before?.listed && wanted === list.page;
			if (there || (same && !now.listed)) return;
			// The first list belongs to the round the page opened with.
			if (before) round.begin();
			if (now.listed) void list.go(otherReach ? 1 : wanted);
			if (!same) void loadFacets();
			if (otherReach && wanted !== 1) void goToPage(1, true);
		});
	});

	// What the page shows is read again where it stands, once for a burst: its rows for a step of
	// a document being processed, its numbers too (the count, the facets, the lenses, the years,
	// the stream) for an event that may change them, after a reconnect of the event stream and
	// after an action of the page, whose own event comes with it.
	let numbers = false;
	const refresh = coalesced(
		() => {
			if (numbers) round.begin();
			if (!streaming) void list.refresh();
			if (!numbers) return;
			numbers = false;
			void loadFacets();
			void loadLensCounts();
			void loadArchive();
			streamVersion += 1;
		},
		() => bulk.pause
	);
	function refreshAll() {
		if (gone) return; // an action taken back from its toast, later
		numbers = true;
		refresh();
	}
	onChange(() => events.generation, refreshAll);

	// Back from a document one stands where one stood (`lib/list-place.svelte.ts`), once the list
	// or the lanes of the stream stand, those of its own filters: the back button brings the place
	// in the snapshot, the document's way back in its history entry; the focus on that document.
	const place = new ListPlace();
	export const snapshot = {
		capture: (): Place => ({ y: window.scrollY }),
		restore: (kept: Place) => place.want(kept)
	};
	beforeNavigate(() => returnTo.rememberPlace('documents', { y: window.scrollY }));
	const streamQuery = $derived(apiQuery(filters, scope.allUsers));
	let lanesOf = $state.raw<typeof streamQuery | null>(null);
	const lanesStand = $derived(JSON.stringify(lanesOf) === JSON.stringify(streamQuery));
	$effect(() => {
		const stands = streaming ? lanesStand : list.loaded && !list.loading;
		if (place.wanted && stands) void place.reach(() => listElement);
	});

	// Again when an admin switches the reach.
	onChange(
		() => scope.allUsers,
		() => {
			void pageLookup.load();
			void loadLensCounts();
			void loadArchive();
		}
	);

	onMount(() => {
		place.want(entryState().place);
		place.cameFrom(returnTo.takeDocument());
		if (remembered) {
			const next = writeFilters(new URLSearchParams(page.url.search), remembered);
			void go(next, query, { replace: true }).finally(() => (restoring = false));
		}
		void pageLookup.load();
		void loadLenses();
		void loadArchive();
		void meaningSearch().then((value) => (meaning = value));
		// The magnifier of a narrow header shows the page's own field (`page-search.ts`); opened
		// from it on another page, the field takes the focus at once.
		const withdrawSearch = offerPageSearch(showSearch);
		if (location.hash === '#search') void tick().then(showSearch);
		const stop = events.subscribe((event) => {
			const wanted = listRefresh(event, (id) => list.items.some((item) => item.document.id === id));
			if (wanted === 'all') refreshAll();
			else if (wanted === 'rows') refresh();
		});
		const stopMeaning = events.on('search.meaning_ready', (event) =>
			searchNote.meaningReady(typeof event.query === 'string' ? event.query : '')
		);
		return () => {
			refresh.cancel();
			stop();
			stopMeaning();
			searchNote.dispose();
			withdrawSearch();
		};
	});

	// Filters that waited for the API (conditions being sealed) and the way back of an action may
	// come once the page is left.
	let gone = false;
	onDestroy(() => {
		gone = true;
		dropChanges();
	});

	/** Show the list of `next`, searching for `words` (the words searched for so far; those of a
	 * lens not read yet stay its own): another list from its first page on. A new entry in the
	 * history, unless it is to `replace` this. Done once the address holds it. */
	async function go(
		next: URLSearchParams,
		words: string | undefined = wordsAwaited ? undefined : query,
		entry: { replace?: true } = {}
	) {
		if (gone) return;
		// Between a list and a search the remembered sort of the mode holds.
		const kept = Boolean(words) === searching ? unnamedSort : undefined;
		if (keyOfList(next, words ?? '', kept) !== keyOfList(params, query, sort)) next.delete('page');
		const search = next.toString();
		const url = search ? `?${search}` : page.url.pathname;
		await gotoSearching(url, words, { ...entry, sort: kept, reset: false });
	}

	// What the page shows outside a lens is remembered for the next opening, whether a chip or
	// a link set it; within a lens the filters are the lens's. None (a reset, the last chip
	// removed) forgets them, in `change`.
	$effect(() => {
		if (isFiltered(filters) && !params.has('lens')) rememberFilters(filters, session.user?.id);
	});

	async function change(next: Filters) {
		if (gone) return;
		if (!params.has('lens')) rememberFilters(next, session.user?.id);
		await go(writeFilters(new URLSearchParams(page.url.search), next));
	}

	function search(term: string) {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		const next = new URLSearchParams(page.url.search);
		next.delete('sort');
		next.delete('sort_field');
		// Words search every document: a selection by link ends.
		if (term) next.delete('ids');
		void go(next, term);
	}

	function clearSelection() {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		const next = new URLSearchParams(page.url.search);
		next.delete('ids');
		void go(next);
	}

	function sortBy(value: string) {
		const chosen = value as Sort;
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		const next = new URLSearchParams(page.url.search);
		next.set('sort', chosen);
		if (!isFieldSort(chosen)) next.delete('sort_field');
		void go(next);
		rememberSort(chosen, searching);
	}

	function show(next: Layout) {
		layout = next;
		rememberLayout(next);
		// A link's `layout` has done its work: the choice is the person's from here.
		if (params.has('layout')) {
			// eslint-disable-next-line svelte/prefer-svelte-reactivity
			const next = new URLSearchParams(page.url.search);
			next.delete('layout');
			void go(next);
		}
	}

	// While a list sorts by a field (a lens may), its two directions are offered too.
	const sorts = $derived.by(() => {
		const standard = (searching ? SEARCH_SORTS : LIST_SORTS).map((value) => ({
			value,
			label: sortLabel(value)
		}));
		const field = lookup?.fields.find((entry) => entry.id === sortField);
		if (!field) return standard;
		return [
			...standard,
			...FIELD_SORTS.map((value) => ({ value, label: sortLabel(value, field) }))
		];
	});

	// Without a lens, sorted by a date, the documents stand by month under headings; a lens
	// groups as it says.
	const groups = $derived(
		groupDocuments(list.items, lens?.grouping ?? 'sort', (item) => item.document, {
			sort,
			dueField: lens?.due_field_id ?? null,
			today: serverDay.today(),
			lookup
		})
	);
	function linesOf(item: Item) {
		return cardFields.length > 0
			? cardLines(item.document.fields, cardFields, lens?.due_field_id ?? null, serverDay.today())
			: [];
	}
	// The fields a lens shows on its cards, in its order.
	const cardFields = $derived(
		(lens?.card_field_ids ?? []).flatMap(
			(id) => lookup?.fields.find((field) => field.id === id) ?? []
		)
	);

	// The sums of a lens over all its hits (web/DESIGN.md, "Sums"): of the amount and number
	// fields its cards show; none while words search (as the facets count nothing then).
	let sums = $state<FieldSum[] | null>(null);
	const summed = $derived(lens && !searching ? summedFields(cardFields) : []);
	const summedKey = $derived(summed.map((field) => field.id).join(','));
	const beginSums = latest();
	async function loadSums() {
		const current = beginSums();
		const fields = summed.map((field) => field.id);
		if (fields.length === 0) {
			sums = null;
			return;
		}
		try {
			const found = await unwrap(
				api.GET('/api/v1/documents/sums', {
					params: { query: { ...listQuery(), sum_field_id: fields } }
				})
			);
			if (current()) sums = found.sums;
		} catch {
			// The head stands without its sums.
			if (current()) sums = null;
		}
	}
	// The one way the sums are asked for: when the summed fields or the numbers change; changes
	// in the same moment (a lens opening) make one request.
	$effect(() => {
		void summedKey;
		void sumsVersion;
		void untrack(loadSums);
	});

	// The head that stays (web/DESIGN.md, "Sticky heads"). From the desktop on the tools stand
	// beside the title and, once the page moves, on the line below the header, with a band
	// behind it across the list; below the desktop their row steps aside while the page scrolls
	// down and comes back as it scrolls up (`sticky-head.ts`). The group titles stick on that
	// line, or below the row; while the selection bar of a desktop stands, it owns the line and
	// the titles stick below it.
	// Below `xl` the sort and "Lens bearbeiten" are icons.
	let pageHead = $state<HTMLElement | null>(null);
	let toolRow = $state<HTMLElement | null>(null);
	let toolsWidth = $state(0);
	let toolRowHeight = $state(0);
	let barHeight = $state(0);
	let moved = $state(false);
	let rowStuck = $state(false);
	let rowAside = $state<Aside>({ hidden: false, anchor: 0 });
	const barOnTop = $derived(showBar && !phone.current);
	const groupTop = $derived(
		barOnTop
			? SELECTION_TOP + barHeight + 8
			: desktop.current
				? HEADER + 8
				: rowAside.hidden
					? HEADER
					: HEADER + toolRowHeight
	);
	// What the keyboard reaches is scrolled clear of all that sticks at the top: the header,
	// the tools or the selection bar, and the title of a group (`lib/clear-room.svelte.ts`).
	const GROUP_TITLE = 40;
	$effect(() => keepClear('top', groupTop + GROUP_TITLE));

	function scrolled() {
		// The band once the head of the page (title, count, lenses) has gone below the header.
		moved = (pageHead?.getBoundingClientRect().bottom ?? 0) <= HEADER;
		const row = toolRow?.offsetParent ? toolRow : null;
		rowStuck = row !== null && row.getBoundingClientRect().top <= HEADER + 0.5;
		// Never while one types in it.
		const busy = row?.contains(document.activeElement) ?? false;
		rowAside = busy
			? { hidden: false, anchor: window.scrollY }
			: aside(rowAside, window.scrollY, rowStuck);
	}

	/** The page's own search field takes the focus: below the desktop its row comes back, on a
	 * desktop the page goes up to it by the title. */
	function showSearch() {
		const field = [...document.querySelectorAll<HTMLInputElement>('[data-page-search]')].find(
			(each) => each.offsetParent !== null
		);
		if (!field) return;
		rowAside = { hidden: false, anchor: window.scrollY };
		if (desktop.current && window.scrollY > 0) {
			window.scrollTo({ top: 0, behavior: scrollBehavior() });
		}
		field.focus({ preventScroll: true });
	}
</script>

<svelte:window onscroll={scrolled} onkeydown={keydown} />

<svelte:head><title>{m.nav_documents()} · {m.app_name()}</title></svelte:head>

{#snippet snippetLine(item: Item)}
	{#if item.snippet.length > 0}
		<span class="line-clamp-2 text-sm break-words text-muted-foreground">
			{#each item.snippet as part, index (index)}
				{#if part.match}
					<Mark>{part.text}</Mark>
				{:else}{part.text}{/if}
			{/each}
		</span>
	{/if}
{/snippet}

<!-- The page's own search, where the header has none (`header-search.ts`): on a phone in the
row of filters, on a desktop narrow by the title. -->
{#snippet searchForm(compact: boolean)}
	{@const places = searchPlaces(visibleSections().length)}
	<form
		role="search"
		novalidate
		class={compact ? cn('w-64', places.title) : cn('flex min-w-0 flex-1', places.phone)}
		onsubmit={(event) => {
			event.preventDefault();
			search(text.trim());
		}}
	>
		<SearchField
			bind:value={text}
			class="flex-1"
			label={m.documents_search_label()}
			placeholder={lens ? m.header_search_in({ name: lens.name }) : m.search_placeholder()}
			oninput={() => warmSearch()}
			data-page-search
		>
			{#snippet end()}
				{#if query}
					<IconButton
						type="button"
						size="sm"
						label={m.documents_search_clear()}
						onclick={() => {
							text = '';
							search('');
						}}
					>
						<X aria-hidden="true" />
					</IconButton>
				{/if}
			{/snippet}
		</SearchField>
	</form>
{/snippet}

{#snippet sortMenu(compact: boolean)}
	<SortMenu
		options={sorts}
		value={sort}
		short={sortShort(
			sort,
			lookup?.fields.find((field) => field.id === sortField)
		)}
		onchange={sortBy}
		{compact}
		class={compact ? 'shrink-0' : undefined}
	/>
{/snippet}

{#snippet lensLinks(variant: 'list' | 'chips')}
	<Lenses
		{lenses}
		{variant}
		active={lens?.id ?? null}
		href={(entry) => `?${lensParams(entry, serverDay.today())}`}
		allHref={page.url.pathname}
		{changed}
		counts={lensCounts}
		trashHref={PAGES.trash}
		onadd={lookup ? () => edit(null) : undefined}
		onimport={(way) => {
			importWay = way;
			importing = true;
		}}
		onorder={() => (ordering = true)}
	/>
{/snippet}

{#snippet selectButton(compact: boolean)}
	<SelectionMode
		icon
		class={compact ? 'shrink-0' : ''}
		on={selecting}
		onchange={(on) => (on ? (selecting = true) : endSelecting())}
	/>
{/snippet}

{#snippet bulkBar()}
	<DocumentsBulkBar
		count={chosenCount}
		all={allHits}
		offerAll={beyondPage && hits !== null && (searching ? !tally?.atLeast : hits <= MAX_DOCUMENTS)
			? hits
			: null}
		unknown={tally?.atLeast}
		limit={!allHits && !searching && hits !== null && hits > MAX_DOCUMENTS ? MAX_DOCUMENTS : null}
		capped={allHits && searching && tally && tally.total > MAX_HITS ? MAX_HITS : null}
		{selection}
		run={bulk}
		{lookup}
		onpage={choosePage}
		onall={() => (allHits = true)}
		onclear={letGo}
		onend={endSelecting}
		{merge}
		sums={allHits
			? sums && sumLine(sums, summed)
			: sumLine(sumsOf(chosenDocuments, summed), summed)}
		types={chosenTypes}
		bind:height={barHeight}
	/>
{/snippet}

<!-- The filter bar beside the list, with its foot, or in the sheet below the desktop, whose foot
is its own. -->
{#snippet filterPanel(beside: boolean)}
	{#if lookup}
		<FilterPanel
			bind:this={
				() => (beside ? asidePanel : null),
				(panel) => {
					if (beside) asidePanel = panel;
				}
			}
			{filters}
			{lookup}
			{facets}
			showCounts={!searching}
			onchange={change}
			shown={shownCount}
			total={lensCounts.all ?? null}
			archive={archiveYears}
			{lenses}
			footer={beside}
		/>
	{/if}
{/snippet}

<div class="flex flex-col gap-6" data-roomy>
	<!-- From the desktop on (web/DESIGN.md, "Sticky heads"): once the head of the page has gone
	below the header, a band behind the line below it, across the list. The tools beside the
	title stay on that line; while the selection bar owns it, they scroll away with the title.
	Neither takes room. -->
	<div class="sticky top-16 z-20 -order-2 -mb-6 hidden h-0 lg:block" aria-hidden="true">
		<div
			class={['absolute right-0 border-b bg-background', collapsed ? 'left-0' : 'left-80']}
			class:invisible={!moved}
			style:height={`${barOnTop ? groupTop - HEADER : HEADER - 8}px`}
		></div>
	</div>
	<div bind:this={pageHead} class="flex flex-col gap-3" style:--tools-width={`${toolsWidth}px`}>
		<!-- As high as the head of every other page (`PageHeader`); on a desktop the tools above
		stand at its end. -->
		<div
			class="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-1 max-sm:min-h-11 lg:pr-(--tools-width)"
		>
			<!-- Collapses the filters beside the list; collapsed, it counts the active ones. -->
			<IconButton
				variant="outline"
				class="relative hidden lg:inline-flex"
				label={collapsed
					? activeFilters > 0
						? m.filters_expand_active({ count: formatNumber(activeFilters) })
						: m.filters_expand()
					: m.filters_collapse()}
				aria-expanded={!collapsed}
				aria-controls={collapsed ? undefined : asideId}
				onclick={toggleFilters}
			>
				{#if collapsed}
					<PanelLeftOpen aria-hidden="true" />
					{#if activeFilters > 0}
						<span
							class="absolute -top-1 -right-1 grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs font-semibold text-primary-foreground tabular-nums"
							aria-hidden="true"
						>
							{activeFilters}
						</span>
					{/if}
				{:else}
					<PanelLeftClose aria-hidden="true" />
				{/if}
			</IconButton>
			<PageTitle>{lens?.name ?? m.nav_documents()}</PageTitle>
			<p class="text-sm text-muted-foreground" aria-live="polite">
				{#if searching && tally}
					{#if tally.words === null || tally.total <= tally.words}
						{(tally.atLeast ? m.search_total_at_least : m.search_total)({
							count: formatNumber(tally.total)
						})}
					{:else if tally.words > 0}
						{(tally.atLeast ? m.search_total_meaning_at_least : m.search_total_meaning)({
							count: formatNumber(tally.words)
						})}
					{:else}
						{m.search_meaning_only()}
					{/if}
				{:else if facets && !searching}
					{m.documents_total({ count: formatNumber(facets.total) })}
					{#each summed as field (field.id)}
						{@const text = sums && sumText(sums, field)}
						{#if text}
							<span aria-hidden="true">·</span>
							<span>
								{field.name}
								<span class="font-medium text-foreground tabular-nums">{text}</span>
							</span>
						{/if}
					{/each}
				{/if}
			</p>
			<div class="ml-auto flex items-center gap-2">
				{@render searchForm(true)}
				{#if lens && lookup}
					<!-- Narrower, an icon with its name as tooltip (DESIGN.md, "Page frame"); on a
					desktop a button among the tools. -->
					<IconButton
						variant="outline"
						class="lg:hidden"
						label={m.lens_edit()}
						onclick={() => edit(lens)}
					>
						<Pencil aria-hidden="true" />
					</IconButton>
				{/if}
			</div>
		</div>
		<div class={[!collapsed && 'lg:hidden']}>
			{@render lensLinks('chips')}
		</div>
	</div>

	<!-- The tools of a desktop. In the document they follow the title and the search; on the
	page they stand before the head (`-order-1`), where their holder of no height sticks to the
	line below the header. -->
	<div class={['z-30 -order-1 -mb-6 hidden h-0 lg:block', barOnTop ? 'relative' : 'sticky top-18']}>
		<div
			bind:clientWidth={toolsWidth}
			class="absolute top-0 right-0 flex items-center gap-2 bg-background pl-3"
		>
			{#if !streaming}{@render sortMenu(!wideDesktop.current)}{@render selectButton(false)}{/if}
			<Segmented
				names="hidden"
				label={m.layout_label()}
				value={layout}
				options={LAYOUTS.map((value) => ({
					value,
					label: LAYOUT_LABELS[value](),
					icon: LAYOUT_ICONS[value]
				}))}
				onchange={(next) => show(next as Layout)}
			/>
			{#if lens && lookup && wideDesktop.current}
				<Button variant="outline" onclick={() => edit(lens)}>
					<Pencil aria-hidden="true" />
					{m.lens_edit()}
				</Button>
			{:else if lens && lookup}
				<IconButton variant="outline" label={m.lens_edit()} onclick={() => edit(lens)}>
					<Pencil aria-hidden="true" />
				</IconButton>
			{/if}
		</div>
	</div>

	<div class="flex gap-8">
		{#if !collapsed}
			<aside id={asideId} class="hidden w-72 shrink-0 lg:block" aria-label={m.filters_title()}>
				<!-- Higher than the window, it scrolls as a whole; its parts keep their height, so
				the filters' card is never cut. -->
				<div
					class="sticky top-20 flex max-h-[calc(100dvh-6rem)] flex-col gap-4 overflow-y-auto pr-1 pb-4 *:shrink-0"
				>
					{@render lensLinks('list')}
					{@render filterPanel(true)}
				</div>
			</aside>
		{/if}
		<div class="flex min-w-0 flex-1 flex-col gap-6" style:--group-top={`${groupTop}px`}>
			<!-- Below the desktop the filters, sort and layout stand in a row, on a phone beside
			the page's own search. It sticks below the header, steps aside while the page scrolls
			down and comes back as it scrolls up (web/DESIGN.md, "Sticky heads"); not while the
			selection bar of a tablet owns the line. -->
			<div
				bind:this={toolRow}
				bind:offsetHeight={toolRowHeight}
				class={[
					'-mx-4 -my-2 flex items-center justify-end gap-2 bg-background px-4 py-2 sm:-mx-8 sm:px-8 lg:hidden',
					rowStuck && !rowAside.hidden ? 'border-b' : 'border-b border-transparent',
					!barOnTop && 'sticky top-16 z-30 motion-safe:transition-transform',
					rowAside.hidden && '-translate-y-full'
				]}
			>
				{@render searchForm(false)}
				<IconButton
					variant="outline"
					class="relative shrink-0"
					label={m.filters_open()}
					aria-haspopup="dialog"
					aria-expanded={filtersOpen}
					onclick={() => (filtersOpen = true)}
				>
					<SlidersHorizontal aria-hidden="true" />
					{#if activeFilters > 0}
						<span
							class="absolute -top-1 -right-1 grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs font-semibold text-primary-foreground tabular-nums"
							aria-hidden="true"
						>
							{activeFilters}
						</span>
					{/if}
				</IconButton>
				<!-- Title and close stay at the top, reset and show at the bottom; between them the
				filters scroll. -->
				<!-- Always 85 % high, also while the search of the filters changes what stands in
				it. -->
				<PhoneSheet bind:open={filtersOpen} title={m.filters_title()}>
					{#snippet close()}
						<IconButton label={m.close()} onclick={() => (filtersOpen = false)}>
							<X aria-hidden="true" />
						</IconButton>
					{/snippet}
					<div class="min-h-0 flex-1 overflow-y-auto overscroll-contain border-t p-4">
						{@render filterPanel(false)}
					</div>
					{#snippet footer()}
						<Button
							variant="ghost"
							disabled={!isFiltered(filters)}
							onclick={() => void change(NO_FILTERS)}
						>
							{m.filters_reset()}
						</Button>
						<Button class="flex-1" onclick={() => (filtersOpen = false)}>
							{shownCount === null
								? m.filters_show_all()
								: m.filters_show({ count: formatNumber(shownCount) })}
						</Button>
					{/snippet}
				</PhoneSheet>
				{#if !streaming}{@render sortMenu(true)}{@render selectButton(true)}{/if}
				<!-- The layout as a menu that shows the current one, as the sort beside it. -->
				<DropdownMenu.Root>
					<DropdownMenu.Trigger>
						{#snippet child({ props })}
							{@const Shown = LAYOUT_ICONS[layout]}
							<IconButton
								{...props}
								variant="outline"
								class="shrink-0"
								label={m.layout_current({ layout: LAYOUT_LABELS[layout]() })}
								tooltip={false}
							>
								<Shown aria-hidden="true" />
							</IconButton>
						{/snippet}
					</DropdownMenu.Trigger>
					<DropdownMenu.Content align="end" class="w-48">
						<DropdownMenu.RadioGroup value={layout} onValueChange={(next) => show(next as Layout)}>
							{#each LAYOUTS as option (option)}
								<DropdownMenu.RadioItem value={option}>
									{LAYOUT_LABELS[option]()}
								</DropdownMenu.RadioItem>
							{/each}
						</DropdownMenu.RadioGroup>
					</DropdownMenu.Content>
				</DropdownMenu.Root>
			</div>
			<!-- Empty without filters, words or changes: then it takes no room, and on a desktop
			the list stands level with the lenses. The filter bar beside the list shows the chosen
			values itself; above the list they stand where it does not (collapsed, narrower). -->
			<div
				class={[
					'flex flex-col gap-3 max-lg:-mt-3',
					!(changed || chipsAbove || selected.length > 0 || lookupError) && 'hidden'
				]}
			>
				{#if lens && changed}
					<LensChanges
						name={lens.name}
						busy={keeping || !(draft.ready || draft.unreadable)}
						problem={draft.unreadable ? m.lens_conditions_unreadable() : undefined}
						onsave={keep}
						onsaveas={() => edit(null)}
						ondiscard={() => lens && void go(lensParams(lens, serverDay.today()), lens.query ?? '')}
					/>
				{/if}
				{#if lookup}
					<ActiveFilters
						{filters}
						{lookup}
						onchange={change}
						selection={selected.length}
						onclearselection={clearSelection}
						values={!barBeside}
						{lenses}
					/>
				{:else if lookupError}
					<LoadProblem problem={lookupError} onretry={() => void pageLookup.load()} />
				{/if}
			</div>

			{#if meaning && searching && searchNote.slow}
				<p class="text-sm text-muted-foreground" aria-live="polite">{m.search_slow()}</p>
			{:else if note}
				<Alert.Root
					role="status"
					aria-live="polite"
					class="flex flex-wrap items-center gap-x-3 gap-y-2"
				>
					<Info aria-hidden="true" />
					<Alert.Description class="min-w-0 flex-1">
						{reasonText(note.reason)}
						{#if note.pending}{m.search_meaning_pending()}{/if}
					</Alert.Description>
					{#if note.ready}
						<Button
							variant="outline"
							size="sm"
							onclick={() => {
								// Other hits in another order: from the first page on.
								searchNote.withMeaning();
								void list.reload();
								if (pageNumber > 1) void goToPage(1);
							}}
						>
							{m.search_with_meaning()}
						</Button>
					{/if}
				</Alert.Root>
			{/if}

			{#if showBar && !phone.current}{@render bulkBar()}{/if}
			{#if streaming && !waiting}
				<StreamView
					query={streamQuery}
					{lookup}
					version={streamVersion}
					onread={(query) => (lanesOf = query)}
				/>
			{:else if list.error}
				<LoadProblem problem={describeError(list.error)} onretry={() => list.retry()}>
					{#if indexDown}
						<Button
							variant="outline"
							onclick={() => {
								text = '';
								search('');
							}}
						>
							{m.search_without_words()}
						</Button>
					{/if}
				</LoadProblem>
			{:else if list.empty}
				<!-- The owl only before the first document (web/DESIGN.md, "Logo and owl"). -->
				<!-- A selection from a link that finds nothing is no empty archive either. -->
				{@const first = !isFiltered(filters) && !searching && selected.length === 0}
				<EmptyNote mascot={first}>
					{isFiltered(filters)
						? m.documents_none_filtered()
						: searching
							? m.search_none()
							: selected.length > 0
								? m.documents_none_selected()
								: m.documents_none()}
					{#snippet action()}
						{#if first}
							<!-- Documents come in through the inbox, the one place to upload. -->
							<a href={PAGES.inbox} class={cn(buttonVariants({ variant: 'outline' }))}>
								<Upload aria-hidden="true" />
								{m.documents_to_inbox()}
							</a>
						{/if}
					{/snippet}
				</EmptyNote>
			{:else}
				<div bind:this={listElement} class="flex flex-col gap-6" aria-busy={list.loading}>
					{#each groups as group (group.key)}
						<section class="flex flex-col gap-3" aria-label={group.label ?? undefined}>
							{#if group.label !== null}
								<GroupTitle
									tone={group.tone}
									count={lens ? formatNumber(group.items.length) : null}
									sum={sumLine(
										sumsOf(
											group.items.map((item) => item.document),
											summed
										),
										summed,
										false
									)}
								>
									{group.label}
								</GroupTitle>
							{/if}
							{#if layout === 'grid'}
								<ul
									class="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(13rem,1fr))]"
								>
									{#each group.items as item (item.document.id)}
										<li class="min-w-0 scroll-my-24" data-list-item={item.document.id}>
											<DocumentCard
												document={item.document}
												{lookup}
												fields={linesOf(item)}
												chosen={selecting && isChosen(item.document.id)}
												onchoose={selecting ? (on) => choose(item.document.id, on) : undefined}
												href={documentHref(item.document.id, 'list')}
												onview={() => view(item.document.id)}
											>
												{@render snippetLine(item)}
											</DocumentCard>
										</li>
									{/each}
								</ul>
							{:else}
								<ul class="flex flex-col gap-2">
									{#each group.items as item (item.document.id)}
										<li class="scroll-my-24" data-list-item={item.document.id}>
											<DocumentRow
												document={item.document}
												{lookup}
												fields={linesOf(item)}
												chosen={selecting && isChosen(item.document.id)}
												onchoose={selecting ? (on) => choose(item.document.id, on) : undefined}
												href={documentHref(item.document.id, 'list')}
												onview={() => view(item.document.id)}
											>
												{@render snippetLine(item)}
												{#snippet aside()}
													{#if item.document.in_inbox}<InboxMark id={item.document.id} />{/if}
													{#if !selecting && canChange(item.document, session.user)}
														<DocumentRowMenu
															document={item.document}
															href={documentHref(item.document.id, 'list')}
															onchanged={refreshAll}
														/>
													{/if}
												{/snippet}
											</DocumentRow>
										</li>
									{/each}
								</ul>
							{/if}
						</section>
					{/each}
				</div>
				{#if (waiting || list.loading) && !list.loaded}
					<Loading />
				{/if}
				<Pagination
					page={list.page}
					total={list.total}
					size={list.size}
					table="documents"
					onchange={(next) => goToPage(next)}
					onsize={resize}
				/>
			{/if}
			{#if showBar && phone.current}{@render bulkBar()}{/if}
		</div>
	</div>
</div>

<BulkSkipped operation={skipped} {lookup} onclose={() => (skipped = null)} />

<OnDemand
	load={() => import('#lib/components/LensEditor.svelte')}
	wanted={editorOpen}
	onfail={() => (editorOpen = false)}
>
	{#snippet children(LensEditor)}
		{#if lookup}
			<LensEditor
				bind:open={editorOpen}
				initial={editing}
				{draft}
				{lookup}
				sample={list.items[0]?.document ?? null}
				today={serverDay.today()}
				{lenses}
				onsaved={saved}
				ondeleted={deleted}
			/>
		{/if}
	{/snippet}
</OnDemand>

<LensOrder bind:open={ordering} {lenses} onchanged={() => void loadLenses()} />
<PresetImportDialog
	bind:open={importing}
	title={m.preset_import_lenses()}
	way={importWay}
	kinds={['lens']}
	onimported={() => void loadLenses()}
/>

{#if merging}
	<PageEditor
		bind:open={mergeOpen}
		document={merging.document}
		mergeWith={merging.others}
		onedited={merged}
	/>
{/if}
