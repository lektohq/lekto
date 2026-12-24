/**
 * The document view: its tabs, what the model said about each field (and where its quote
 * stands on the page), and the place of a document among those waiting in the inbox.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import type { Turn } from '#lib/page-edit.ts';
import type { components } from '#lib/api/schema.ts';
import { BASE_API } from '#lib/api/base.ts';
import { documentHref } from '#lib/candidates.ts';
import { sameValue, type ApiValue } from '#lib/fields.ts';

export type Check = components['schemas']['FieldCheckOut'];
export type Review = components['schemas']['ReviewOut'];
export type Place = components['schemas']['LocationOut'];
export type Box = components['schemas']['BoxOut'];

export const TABS = ['document', 'properties', 'processing'] as const;
export type Tab = (typeof TABS)[number];

/** Whether a change took the document out of the caller's reach: the API answers with its id and
 * no access. */
export function outOfReach<T extends { id: string }>(
	result: T
): result is Exclude<T, { title: string }> {
	return 'access' in result && result.access === null;
}

/** What the tabs read of a URL. */
type Address = { pathname: string; search: string; searchParams: Pick<URLSearchParams, 'get'> };

/** The tabs of before 0.6 by the names they have now. */
const RENAMED: Record<string, Tab> = { metadata: 'properties', log: 'processing' };

/** The tab a URL names (`?tab=`); the document without one, and for the links of before
 * (`?tab=details`, `?tab=content`). */
export function tabOf(url: Address): Tab {
	const tab = url.searchParams.get('tab') ?? '';
	if (Object.hasOwn(RENAMED, tab)) return RENAMED[tab];
	return (TABS as readonly string[]).includes(tab) ? (tab as Tab) : 'document';
}

/** Whether going from `from` to `to` keeps the document tab of the same document, and with it
 * its form: only the view of its panes (or the page shown) changes, which hides a pane and
 * keeps it. */
export function keepsForm(from: Address, to: Address): boolean {
	return from.pathname === to.pathname && tabOf(from) === 'document' && tabOf(to) === 'document';
}

/** The URL of `tab`, keeping the other parameters (`from=inbox`, the view); the step of the
 * processing tab (`?step=`) only stays there. */
export function tabHref(url: Address, tab: Tab): string {
	const params = new URLSearchParams(url.search);
	if (tab === 'document') params.delete('tab');
	else params.set('tab', tab);
	if (tab !== 'processing') params.delete('step');
	return hrefOf(url, params);
}

/** The step of the processing tab a URL names (`?step=`); null for none, or one not in `nodes`. */
export function stepOf(url: Address, nodes: readonly string[]): string | null {
	const step = url.searchParams.get('step');
	return step !== null && nodes.includes(step) ? step : null;
}

/** The URL of the processing tab showing `step` (none: the list of steps), keeping the other
 * parameters. */
export function stepHref(url: Address, step: string | null): string {
	const params = new URLSearchParams(url.search);
	params.set('tab', 'processing');
	if (step === null) params.delete('step');
	else params.set('step', step);
	return hrefOf(url, params);
}

function hrefOf(url: Address, params: URLSearchParams): string {
	const query = params.toString();
	return query ? `${url.pathname}?${query}` : url.pathname;
}

/**
 * The document tab: two panes, each with its switch. On the left the pages
 * or the recognised text, on the right the details (the form) or the facts. Checking takes the
 * pages and the details (once the "details" tab), reading the text and the facts (once
 * "content"); anything in between goes.
 */
export const LEFT = ['pages', 'text'] as const;
export const RIGHT = ['form', 'facts'] as const;
export type Left = (typeof LEFT)[number];
export type Right = (typeof RIGHT)[number];
export interface View {
	left: Left;
	right: Right;
}

const CHECKING: View = { left: 'pages', right: 'form' };
const READING: View = { left: 'text', right: 'facts' };

/** The view a URL names (`?left=`, `?right=`); what it does not name comes from a link of
 * before (`?tab=content` reads), else it checks: no view is remembered. */
export function viewOf(url: Address): View {
	const tab = url.searchParams.get('tab');
	const base = tab === 'content' ? READING : CHECKING;
	const left = url.searchParams.get('left') ?? '';
	const right = url.searchParams.get('right') ?? '';
	return {
		left: (LEFT as readonly string[]).includes(left) ? (left as Left) : base.left,
		right: (RIGHT as readonly string[]).includes(right) ? (right as Right) : base.right
	};
}

/** The URL of the document tab showing `view`, keeping the other parameters but the step of the
 * processing tab. */
export function viewHref(url: Address, view: View): string {
	const params = new URLSearchParams(url.search);
	params.delete('tab');
	params.delete('step');
	params.set('left', view.left);
	params.set('right', view.right);
	return hrefOf(url, params);
}

/** The page a URL asks the document tab to show (`?page=`, from a page image of the processing
 * view); null for none. */
export function pageOf(url: Address): number | null {
	const page = Number(url.searchParams.get('page') ?? '');
	return Number.isInteger(page) && page >= 1 ? page : null;
}

/** The URL of the document tab showing the pages at page `number` (null: the link forgets the
 * page it asked for), the other pane as it is. */
export function pageHref(url: Address, number: number | null): string {
	const params = new URLSearchParams(url.search);
	params.delete('tab');
	params.delete('step');
	params.set('left', 'pages');
	params.set('right', viewOf(url).right);
	if (number === null) params.delete('page');
	else params.set('page', String(number));
	return hrefOf(url, params);
}

type Viewed = Pick<components['schemas']['DocumentDetails'], 'id' | 'media_type' | 'page_count'>;

/** Whether the archive PDF exists: once the text is recognised. Until then the page images stand
 * in, or, before they are rendered, the original PDF. */
export function hasArchive(
	document: Pick<components['schemas']['DocumentDetails'], 'processing'>
): boolean {
	return document.processing.nodes.some(
		(state) => state.node === 'ocr' && state.status === 'done' && state.outcome !== 'failed'
	);
}

/**
 * What the PDF viewer shows of a document: the archive PDF once it exists; before, while no
 * page images stand in, the original if it is a PDF, else nothing (an image is shown once its
 * page image exists). Nothing is asked for that cannot be there yet.
 */
export function viewerSources(document: Viewed, archive: boolean): string[] {
	const base = documentApi(document.id);
	if (archive) return [`${base}/archive`];
	return document.media_type === 'application/pdf' ? [`${base}/original`] : [];
}

/** The document's place in the API; the id as a path segment, whatever it contains. */
const SHORT_ID = /^[0-9a-f]{8,12}$/;

/** The end of an id `id` is, as an assistant links a document by its short id (the last
 * characters of the id), in lower case; null for a whole id or anything else. */
export function shortIdOf(id: string): string | null {
	const lower = id.toLowerCase();
	return SHORT_ID.test(lower) ? lower : null;
}

export function documentApi(id: string): string {
	return `${BASE_API}/documents/${encodeURIComponent(id)}`;
}

/** A page to show as an image (`PageImages`): a page image of the API, or a `data:` URL of an
 * added file's page, turned clockwise as it is to be. */
export interface ShownPage {
	src: string;
	turn?: Turn;
}

/** The image of a page of the document. */
export function pageImageHref(id: string, page: number): string {
	return `${documentApi(id)}/pages/${page}`;
}

/** The preview of the document: its first page, small. */
export function previewHref(id: string): string {
	return `${documentApi(id)}/preview`;
}

export interface FieldEvidence {
	check: Check;
	/** The field waits for a decision. */
	open: boolean;
}

/**
 * The latest check of every field: the open ones (still to decide), else those of the latest
 * classification and field extraction. Keys as the API names fields (`contact`,
 * `field:<id>`).
 */
export function fieldEvidence(review: Review | null): Map<string, FieldEvidence> {
	const found = new Map<string, FieldEvidence>();
	if (!review) return found;
	for (const node of review.nodes) {
		for (const check of node.fields) found.set(check.field, { check, open: false });
	}
	for (const node of review.open) {
		for (const check of node.fields) found.set(check.field, { check, open: true });
	}
	return found;
}

/**
 * What backs a field: a quote that shows the value, a quote it follows from (a customer
 * number for the contact), or nothing in the text.
 */
export type Provenance = 'quote' | 'derived' | 'none';

export function provenance(check: Check): Provenance {
	if (!check.evidence?.trim()) return 'none';
	return check.quote_shows_value === false ? 'derived' : 'quote';
}

/**
 * Whether the places of a check still belong to the field: not once the value differs from
 * what was checked or suggested (someone changed it).
 */
export function placesApply(check: Check, current: ApiValue | string[] | null): boolean {
	const checked = (check.value ?? check.suggestion ?? null) as ApiValue | string[] | null;
	if (checked === null) return true;
	if (Array.isArray(checked) && Array.isArray(current)) {
		return JSON.stringify([...checked].sort()) === JSON.stringify([...current].sort());
	}
	return sameValue(checked as ApiValue, current as ApiValue | null);
}

/** A highlighted passage on a page of the viewer. */
export interface Mark {
	/** The field it belongs to. */
	key: string;
	label: string;
	page: number;
	boxes: Box[];
	/** The quote only leads to the value: drawn dashed. */
	derived: boolean;
	/** Jumped to: drawn stronger for a moment. */
	pinned: boolean;
}

/** The marks of one thing at its `places`. */
export function marksAt(
	places: readonly Pick<Place, 'page' | 'boxes'>[] | null | undefined,
	mark: Pick<Mark, 'key' | 'label'> & Partial<Pick<Mark, 'derived' | 'pinned'>>
): Mark[] {
	return (places ?? []).map(({ page, boxes }) => ({
		derived: false,
		pinned: false,
		...mark,
		page,
		boxes
	}));
}

export function marksOf(
	key: string,
	label: string,
	check: Check,
	{ pinned = false }: { pinned?: boolean } = {}
): Mark[] {
	return marksAt(check.locations, {
		key,
		label,
		derived: provenance(check) === 'derived',
		pinned
	});
}

export interface Neighbours {
	/** From 1; null if the document is not (or no longer) in the list. */
	position: number | null;
	total: number;
	previous: string | null;
	next: string | null;
}

/**
 * The documents before and after `id` among `ids`, in the order of the inbox; none for a
 * document that is not among them (it left the inbox, or the list is another one).
 */
export function neighbours(ids: readonly string[], id: string): Neighbours {
	const index = ids.indexOf(id);
	if (index < 0) return { position: null, total: ids.length, previous: null, next: null };
	return {
		position: index + 1,
		total: ids.length,
		previous: ids[index - 1] ?? null,
		next: ids[index + 1] ?? null
	};
}

/** A document of the inbox as the document view knows it: where it stands there. */
export interface InboxPlace {
	id: string;
	tab: components['schemas']['InboxTab'];
}

/**
 * The places one steps through (the inbox, the document list; web/DESIGN.md, "Navigation between
 * list and detail") read anew: `now` in its order, with each place of `before` that `keeps` and
 * that `now` lacks put back after the nearest place before it that is still there (first if none
 * is). The inbox keeps only the open document (it may leave while shown: seen, confirmed), the
 * list every document it held.
 */
export function keepPlaces<Place extends { id: string }>(
	before: readonly Place[],
	now: readonly Place[],
	keeps: (place: Place) => boolean
): Place[] {
	const places = [...now];
	const ids = new Set(places.map((place) => place.id));
	for (const [index, place] of before.entries()) {
		if (ids.has(place.id) || !keeps(place)) continue;
		let at = 0;
		for (let back = index - 1; back >= 0 && at === 0; back--) {
			at = places.findIndex((item) => item.id === before[back].id) + 1;
		}
		places.splice(at, 0, place);
		ids.add(place.id);
	}
	return places;
}

/** The inbox anew, with the open document `id` kept where it stood before (`keepPlaces`). */
export function keepPlace<Place extends { id: string }>(
	before: readonly Place[],
	now: readonly Place[],
	id: string
): Place[] {
	return keepPlaces(before, now, (place) => place.id === id);
}

/** The places without a document that is gone (deleted, or out of reach). */
export function dropPlace<Place extends { id: string }>(
	places: readonly Place[] | null,
	id: string
): Place[] | null {
	return places?.filter((place) => place.id !== id) ?? null;
}

/**
 * The document to open after confirming `id`: the next one in the inbox that waits for a
 * decision (yellow or red), else the first such before it; never one in processing or a new
 * one. Null if none is left: back to the inbox.
 */
export function nextDecision(places: readonly InboxPlace[], id: string): string | null {
	const index = places.findIndex((place) => place.id === id);
	const order = index < 0 ? places : [...places.slice(index + 1), ...places.slice(0, index)];
	return (
		order.find((place) => place.id !== id && (place.tab === 'review' || place.tab === 'intervene'))
			?.id ?? null
	);
}

/** A document opened from the inbox: its neighbours are the inbox's. */
export function inboxDocument(id: string): string {
	return `${documentHref(id)}?from=inbox`;
}

/** A document opened from the document list: its neighbours are the list's
 * (`lib/list-places.ts`). */
export function listDocument(id: string): string {
	return `${documentHref(id)}?from=list`;
}

/** The places of a quote by page: one per page, with the boxes of every place on it, in
 * page order (a name printed three times on page 9 is one chip). */
export function byPage(places: readonly Place[]): Place[] {
	const pages = new Map<number, Place>();
	for (const place of places) {
		const found = pages.get(place.page);
		if (found) found.boxes = [...found.boxes, ...place.boxes];
		else pages.set(place.page, { page: place.page, boxes: [...place.boxes] });
	}
	return [...pages.values()].sort((a, b) => a.page - b.page);
}

/** The inbox is read in pages of the most `GET /inbox` takes (`tests/api-limits.test.ts`). */
export const INBOX_PAGE_MAX = 200;
/** How far previous/next looks into the inbox; a document further back is opened from the
 * inbox's own list. */
export const INBOX_PLACES_MAX = 1000;

/** How long the viewer may take to lay out its pages once shown: a place is revealed again
 * after each of these waits, in milliseconds. */
export const REVEAL_WAITS = [300, 900, 1800] as const;

/** How long the Beam waits before it scrolls to a place, in milliseconds: who pages through the
 * documents or the places quickly scrolls to none on the way. */
export const BEAM_REVEAL_WAIT = 120;

/** Reveals that wait for the viewer's layout. `soon` drops the ones of before; `drop` drops
 * all, when another document opens or the page is left. */
export function laterReveals() {
	let timers: ReturnType<typeof setTimeout>[] = [];
	function drop() {
		for (const timer of timers) clearTimeout(timer);
		timers = [];
	}
	return {
		soon(reveal: () => void) {
			drop();
			timers = REVEAL_WAITS.map((wait) => setTimeout(reveal, wait));
		},
		drop
	};
}
