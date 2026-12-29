/**
 * The focus does not go with what had it (web/DESIGN.md, "Focus"). Where the element with the focus
 * leaves the page, by its own action or by an event, a browser lets the focus fall to `body`:
 * the keys of a list or a layer reach nothing any more, and a screen reader stands nowhere.
 * Here what takes the place of what is gone gets it: what stands there instead, the same control
 * of the next row or chip (else of the one before), what follows in a named group (the button that
 * adds another), or the control or heading right before it.
 * A layer gives it back to what opened it, or to what stands in that one's place by then, or
 * before it where it takes none any more.
 *
 * A place that knows better (the field that adds a row, the new entry) gives it itself, and a
 * navigation to another page does as SvelteKit has it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
 */
import { readyForFocus } from '#lib/disabled-when.ts';
import { coarsePointer } from '#lib/touch.svelte.ts';

/** What lies over the page and gives the focus back. */
const LAYER =
	'[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"], [data-sonner-toaster]';
/** A part one reads for itself, under its heading. */
const PART = `section, article, aside, main, ${LAYER}`;
/** What belongs together under one name: the values of a field with the button for another. */
const GROUP = '[role="group"], fieldset[aria-labelledby]';
const HEADING = 'h1, h2, h3, h4, h5, h6, [role="heading"]';
/** What is pressed, not what is typed into. */
const CONTROL =
	'a[href], button, select, summary, input[type="checkbox"], input[type="radio"], input[type="color"], [role="button"]';
/** The help beside a name: the name itself is the better place. */
const HELP = '[data-help]';
/** An entry of a list, whatever its state makes of its look. */
const ENTRY = 'li, tr, [role="listitem"], [role="row"], [role="option"], [data-list-item]';

/** Where the focus stands, on the page or in a layer over it. */
interface Stand {
	element: HTMLElement;
	layer: Element | null;
	/** Where it stood before the layer opened. */
	from: Stand | null;
	/** The page it stood on. */
	path: string;
}

/** Where something stood that is gone: between what is still there. */
interface Gap {
	parent: Node;
	before: Node | null;
	after: Node | null;
	/** The outermost of what went with it. */
	root: HTMLElement;
	/** What came in the same change. */
	fresh: Set<Node>;
}

let now: Stand | null = null;
/** Since a key went down, an heir got the focus, or it went into a layer or out of one. */
let handed = false;

const nowhere = () =>
	!document.activeElement ||
	document.activeElement === document.body ||
	document.activeElement === document.documentElement;

const seen = (element: HTMLElement) =>
	(element.checkVisibility?.({ visibilityProperty: true }) ?? true) &&
	!element.closest('[inert], [aria-hidden="true"]');

const takes = (control: HTMLElement) =>
	!control.matches(`:disabled, ${HELP}`) && control.tabIndex >= 0 && seen(control);

/** Whether one types into it: under a finger that would bring the keyboard up. */
const typed = (element: HTMLElement) =>
	element.matches('input, textarea, [contenteditable]') && !element.matches(CONTROL);

/** The controls in the element, itself among them. */
const controlsOf = (element: HTMLElement) =>
	[element, ...element.querySelectorAll<HTMLElement>(CONTROL)].filter((one) =>
		one.matches(CONTROL)
	);

const firstOf = (element: HTMLElement) => controlsOf(element).find(takes) ?? null;

/** Gone, and not merely at another place. */
const removalOf = (node: Node, records: MutationRecord[]) =>
	records.findLast(({ removedNodes }) => [...removedNodes].includes(node));

/** The topmost of what left the page with the node. */
function top(node: Node): Node {
	while (node.parentNode && !(node.parentNode instanceof DocumentFragment)) node = node.parentNode;
	return node;
}

function gapOf(gone: Node, records: MutationRecord[]): Gap | null {
	let root = top(gone);
	let record = removalOf(root, records);
	// What it stood in went too, after it: the gap is there.
	for (const met = new Set([root]); record && !record.target.isConnected; met.add(root)) {
		root = top(record.target);
		if (met.has(root)) return null;
		record = removalOf(root, records);
	}
	if (!record || !(root instanceof HTMLElement)) return null;
	const parent = record.target;
	/** What stands next to the gap on one side, past what went with it. */
	const beside = (node: Node | null, way: 'previousSibling' | 'nextSibling'): Node | null => {
		for (const met = new Set<Node>(); node && node.parentNode !== parent;) {
			if (met.has(node)) return null;
			met.add(node);
			node = removalOf(node, records)?.[way] ?? null;
		}
		return node;
	};
	return {
		parent,
		before: beside(record.previousSibling, 'previousSibling'),
		after: beside(record.nextSibling, 'nextSibling'),
		root,
		fresh: new Set(records.flatMap(({ addedNodes }) => [...addedNodes]))
	};
}

/** Whether the one comes after the other in the document. */
const isAfter = (one: Node, other: Node) =>
	(other.compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;

/** Whether the two are entries of one list: of one kind, or drawn alike. */
const alike = (one: HTMLElement, other: HTMLElement) =>
	one.tagName === other.tagName &&
	(one.matches(ENTRY) || one.getAttribute('class') === other.getAttribute('class'));

/** The control of the entry that does there what `gone` did in its own (`root`), else its first. */
function sameIn(entry: HTMLElement, root: HTMLElement, gone: HTMLElement): HTMLElement | null {
	const like = (control: HTMLElement) =>
		control.tagName === gone.tagName && control.className === gone.className;
	const place = controlsOf(root).filter(like).indexOf(gone);
	const same = controlsOf(entry).filter(like)[place];
	return same && takes(same) ? same : firstOf(entry);
}

/** What came in the place of what is gone. */
function instead({ parent, before, root, fresh }: Gap, gone: HTMLElement): HTMLElement | null {
	const blank = (node: Node) => !(node instanceof Element) && !(node as Text).data?.trim();
	const passes = (node: Node) => fresh.has(node) || blank(node);
	let old = before;
	while (old && passes(old)) old = old.previousSibling;
	let node = old ? old.nextSibling : parent.firstChild;
	for (; node && passes(node); node = node.nextSibling) {
		if (!(node instanceof HTMLElement)) continue;
		const control = alike(node, root) ? sameIn(node, root, gone) : firstOf(node);
		if (control) return control;
	}
	return null;
}

/** The same control of the entry after, else of the one before. */
function next({ before, after, root }: Gap, gone: HTMLElement): HTMLElement | null {
	const entry = (node: Node | null, way: 'previousSibling' | 'nextSibling') => {
		while (node && !(node instanceof HTMLElement)) node = node[way];
		return node && alike(node, root) ? sameIn(node, root, gone) : null;
	};
	return entry(after, 'nextSibling') ?? entry(before, 'previousSibling');
}

/** The control that follows the gap in its named group. */
function rightAfter({ parent, after }: Gap): HTMLElement | null {
	const group = (parent instanceof Element ? parent : parent.parentElement)?.closest(GROUP);
	const stands = (control: HTMLElement) =>
		after
			? after.contains(control) || isAfter(control, after)
			: !parent.contains(control) && isAfter(control, parent);
	const controls = group ? [...group.querySelectorAll<HTMLElement>(CONTROL)] : [];
	return controls.find((control) => stands(control) && takes(control)) ?? null;
}

/** The control or heading right before the gap, within its part of the page, else around it; a
 * column beside it is no neighbour. */
function rightBefore({ parent, before }: Pick<Gap, 'parent' | 'before'>): HTMLElement | null {
	const at = before ?? parent;
	const stands = (element: HTMLElement) =>
		((before?.contains(element) ?? false) || isAfter(at, element)) &&
		(element.closest('aside')?.contains(parent) ?? true);
	const partOf = (node: Node | null) =>
		(node instanceof Element ? node : node?.parentElement)?.closest(PART) ?? null;
	for (let part = partOf(parent); part; part = partOf(part.parentElement)) {
		const found = [...part.querySelectorAll<HTMLElement>(`${CONTROL}, ${HEADING}`)].findLast(
			(element) => stands(element) && (element.matches(HEADING) ? seen(element) : takes(element))
		);
		if (found) return found;
		if (part.matches(LAYER)) return null;
	}
	return null;
}

function heirOf(gone: HTMLElement, records: MutationRecord[]): HTMLElement | null {
	const gap = gapOf(gone, records);
	return gap && (instead(gap, gone) ?? next(gap, gone) ?? rightAfter(gap) ?? rightBefore(gap));
}

function give(element: HTMLElement) {
	// A heading takes the focus by script only.
	if (element.matches(HEADING) && !element.hasAttribute('tabindex')) element.tabIndex = -1;
	readyForFocus(element);
	element.focus({ preventScroll: true });
	handed = true;
}

/** What opened the layer of `above` is gone, and `below` names its heir. bits-ui then leads the
 * focus of the layer below to its first control (`FocusScope`, right after this), though it stands
 * above: an open layer takes it back itself, of one that closes the heir gets it. */
function keepPlace(above: Stand, below: Stand) {
	const { from } = above;
	queueMicrotask(() => {
		if (now?.layer === above.layer) now.from = from;
		else if (now?.layer === below.layer) give(below.element);
	});
}

function changed(records: MutationRecord[]) {
	const stood = now?.element;
	// What opened a layer may go while the layer is open: its heir waits in its place.
	for (let stand = now; stand; stand = stand.from) {
		if (stand.element.isConnected || (stand.layer && !stand.layer.isConnected)) continue;
		stand.element = heirOf(stand.element, records) ?? stand.element;
		if (now && stand !== now) keepPlace(now, stand);
	}
	while (now && !now.element.isConnected) now = now.from;
	if (!now || !stood || !nowhere() || now.path !== location.pathname) return;
	const { element } = now;
	if (element === stood) {
		// Still there: it was moved, or else the person had left it.
		if (!records.some((r) => [...r.removedNodes].some((n) => n.contains(stood)))) return;
	} else if (coarsePointer.current && typed(element)) return;
	give(element);
	if (!nowhere()) return;
	// It takes none: disabled by what the layer did, or hidden.
	const before = rightBefore({ parent: element.parentNode!, before: element.previousSibling });
	if (before) give(before);
}

function came({ target }: FocusEvent) {
	if (!(target instanceof HTMLElement)) return;
	const layer = target.closest(LAYER);
	let same = now;
	while (same && same.layer !== layer) same = same.from;
	const from = same ? same.from : layer ? now : null;
	if (now && now.layer !== layer) handed = true;
	now = { element: target, layer, from, path: location.pathname };
}

function left({ target, relatedTarget }: FocusEvent) {
	if (relatedTarget) return;
	// Let go of by the person or by the code, and still there: nothing went with it. What is hidden
	// lost it to the browser, and goes next (the box of an info tip).
	setTimeout(() => {
		const stood = now?.element;
		if (stood && stood === target && stood.isConnected && seen(stood) && nowhere()) now = null;
	}, 0);
}

/** A key still held repeats: what it pressed is gone, and it presses neither its heir nor what
 * opened the layer it closed (which would open it again). */
function pressed(event: KeyboardEvent) {
	if (!event.repeat) handed = false;
	else if (handed && (event.key === 'Enter' || event.key === ' ')) event.preventDefault();
}

/** Keep the focus from here on; returns what ends it. */
export function keepFocus(): () => void {
	const observer = new MutationObserver(changed);
	observer.observe(document.body, { childList: true, subtree: true });
	document.addEventListener('focusin', came, true);
	document.addEventListener('focusout', left, true);
	document.addEventListener('keydown', pressed, true);
	return () => {
		observer.disconnect();
		document.removeEventListener('focusin', came, true);
		document.removeEventListener('focusout', left, true);
		document.removeEventListener('keydown', pressed, true);
		now = null;
	};
}
