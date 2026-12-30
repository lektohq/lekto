/**
 * The document view: its tabs, and what the model said about each field (and where its quote
 * stands on the page).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { tabFrom, type Params } from '#lib/addresses.ts';
import type { Turn } from '#lib/page-edit.ts';
import type { components } from '#lib/api/schema.ts';
import { BASE_API } from '#lib/api/base.ts';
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
type Address = { pathname: string; search: string; searchParams: Params };

/** The tabs of before 0.6 by the names they have now. */
const RENAMED: Record<string, Tab> = { metadata: 'properties', log: 'processing' };

/** The tab a URL names (`?tab=`); the document without one, and for the links of before
 * (`?tab=details`, `?tab=content`). */
export function tabOf(url: Address): Tab {
	const tab = url.searchParams.get('tab') ?? '';
	if (Object.hasOwn(RENAMED, tab)) return RENAMED[tab];
	return tabFrom(url.searchParams, TABS, 'document');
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

type Viewed = Pick<
	components['schemas']['DocumentDetails'],
	'id' | 'media_type' | 'page_count' | 'processing' | 'sha256'
>;

/** The reading of the text that wrote the archive PDF. */
const archived = (document: Pick<Viewed, 'processing'>) =>
	document.processing.nodes.find(
		(state) => state.node === 'ocr' && state.status === 'done' && state.outcome !== 'failed'
	);

/** Whether the archive PDF exists: once the text is recognised. Until then the original PDF or
 * the page images stand in. */
export function hasArchive(document: Pick<Viewed, 'processing'>): boolean {
	return archived(document) !== undefined;
}

/** What the viewer is to show of a document. */
export interface ViewerFile {
	/** Another one is another file, also at the same address. */
	version: string;
	/** Where the PDF is; null where there is none to open: the page images stand in. */
	sources: string[] | null;
}

/**
 * What the PDF viewer shows of a document: the archive PDF once it exists; before, while no
 * page images stand in, the original if it is a PDF, else nothing (an image is shown once its
 * page image exists). Nothing is asked for that cannot be there yet. A new version of the
 * original and a text read anew are other files.
 */
export function viewerFile(document: Viewed): ViewerFile {
	const base = documentApi(document.id);
	const reading = archived(document);
	if (reading)
		return {
			version: `archive:${document.sha256}:${reading.finished_at}`,
			sources: [`${base}/archive`]
		};
	if (document.page_count) return { version: `images:${document.sha256}`, sources: null };
	return {
		version: `original:${document.sha256}`,
		sources: document.media_type === 'application/pdf' ? [`${base}/original`] : []
	};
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
