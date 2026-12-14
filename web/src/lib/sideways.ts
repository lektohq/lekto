/**
 * A row that stays one line and scrolls sideways where it is wider than its room, with a fade
 * at the cut edge (web/DESIGN.md, "Tabs and switches"): the `TabBar`, `Segmented`, a row of
 * badges (`SidewaysRow`). `sideways` marks the edges that have more behind them, `SIDEWAYS_FADE`
 * draws the fade from the marks, `centre` brings the chosen one into view. A column that scrolls
 * downwards within a greatest height (the lenses, web/DESIGN.md "Lenses") does the same with
 * `downwards`, `DOWNWARD_FADE` and `reveal`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import type { Attachment } from 'svelte/attachments';

/** The fade at each edge `sideways` marks. */
export const SIDEWAYS_FADE = [
	'data-more-end:[mask-image:linear-gradient(to_right,black_85%,transparent)]',
	'data-more-start:[mask-image:linear-gradient(to_left,black_85%,transparent)]',
	'data-more-start:data-more-end:[mask-image:linear-gradient(to_right,transparent,black_15%,black_85%,transparent)]'
].join(' ');

/** The fade at each edge `downwards` marks. */
export const DOWNWARD_FADE = [
	'data-more-end:[mask-image:linear-gradient(to_bottom,black_85%,transparent)]',
	'data-more-start:[mask-image:linear-gradient(to_top,black_85%,transparent)]',
	'data-more-start:data-more-end:[mask-image:linear-gradient(to_bottom,transparent,black_15%,black_85%,transparent)]'
].join(' ');

/** How far the room scrolls along one axis: where it stands, how long its content is, how
 * much of it shows. */
const AXES = {
	x: (room: HTMLElement) => [room.scrollLeft, room.scrollWidth, room.clientWidth],
	y: (room: HTMLElement) => [room.scrollTop, room.scrollHeight, room.clientHeight]
} as const;

/** Marks which edges of the row have more behind them (`data-more-start`, `data-more-end`),
 * as it scrolls and as it or what stands in it changes its size or its number. */
export const sideways: Attachment<HTMLElement> = (room) => marking(room, 'x');

/** As `sideways`, for a column that scrolls downwards: the top is the start. */
export const downwards: Attachment<HTMLElement> = (room) => marking(room, 'y');

function marking(room: HTMLElement, axis: keyof typeof AXES): () => void {
	const measure = () => {
		const [at, length, shown] = AXES[axis](room);
		room.toggleAttribute('data-more-start', at > 1);
		room.toggleAttribute('data-more-end', length - shown - at > 1);
	};
	const sizes = new ResizeObserver(measure);
	const watch = () => {
		sizes.disconnect();
		sizes.observe(room);
		for (const child of room.children) sizes.observe(child);
		measure();
	};
	const children = new MutationObserver(watch);
	children.observe(room, { childList: true });
	room.addEventListener('scroll', measure, { passive: true });
	watch();
	return () => {
		sizes.disconnect();
		children.disconnect();
		room.removeEventListener('scroll', measure);
	};
}

/** Scrolls the row so that the chosen one of it (`selector`) stands in its middle. */
export function centre(room: HTMLElement | null, selector: string): void {
	const chosen = room?.querySelector<HTMLElement>(selector);
	if (!room || !chosen) return;
	room.scrollLeft = Math.max(0, chosen.offsetLeft - (room.clientWidth - chosen.offsetWidth) / 2);
	// The marks follow at once.
	room.dispatchEvent(new Event('scroll'));
}

/** `centre` now and again whenever the fonts of the page have loaded, which changes the widths of
 * what stands in the row; returns what ends the listening. Only the row scrolls, not the page. */
export function centred(room: HTMLElement | null, selector: string): () => void {
	centre(room, selector);
	const fonts = document.fonts;
	const again = () => centre(room, selector);
	fonts?.addEventListener('loadingdone', again);
	return () => fonts?.removeEventListener('loadingdone', again);
}

/** Scrolls the column so that the chosen one of it (`selector`) stands in its middle, unless it
 * shows already clear of a fading edge; the page around it stays where it is. */
export function reveal(room: HTMLElement | null, selector: string): void {
	const chosen = room?.querySelector<HTMLElement>(selector);
	if (!room || !chosen) return;
	const box = room.getBoundingClientRect();
	const item = chosen.getBoundingClientRect();
	const top = item.top - box.top;
	const bottom = item.bottom - box.top;
	// The fades take 15 % at an edge with more behind it (`DOWNWARD_FADE`).
	const fade = room.clientHeight * 0.15;
	const below = room.scrollHeight - room.clientHeight - room.scrollTop;
	const clear = top >= (room.scrollTop > 1 ? fade : 0);
	if (clear && bottom <= room.clientHeight - (below > 1 ? fade : 0)) return;
	room.scrollTop = Math.max(0, room.scrollTop + top - (room.clientHeight - item.height) / 2);
	// The marks follow at once.
	room.dispatchEvent(new Event('scroll'));
}
