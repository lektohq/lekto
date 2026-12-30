<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.
	import { scrollBehavior } from '#lib/motion.ts';
	import { formatNumber, formatPercent } from '#lib/i18n.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import Columns2 from '@lucide/svelte/icons/columns-2';
	import File from '@lucide/svelte/icons/file';
	import LayoutGrid from '@lucide/svelte/icons/layout-grid';
	import Minus from '@lucide/svelte/icons/minus';
	import Plus from '@lucide/svelte/icons/plus';
	import { mergeProps } from 'bits-ui';
	import { getContext, onMount, tick, type Snippet } from 'svelte';
	import type { Attachment } from 'svelte/attachments';
	import Segmented from '#lib/components/Segmented.svelte';
	import type { Mark, Place } from '#lib/document-view.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { scrollerOf } from '#lib/scroller.ts';
	import { cn } from '#lib/utils.ts';
	import { zoomGestures } from '#lib/viewer/gestures.ts';
	import {
		anchorOn,
		bounded,
		fitZoom,
		LAYOUTS,
		layoutAt,
		rowAt,
		shiftFor,
		type Anchor,
		type Layout,
		type PageSize,
		type Point,
		type Room
	} from '#lib/viewer/zoom.ts';
	import { TEXT_HINT, type TextHint } from '#lib/viewer/text-hint.ts';
	import { Separator } from '#lib/components/ui/separator/index.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import { isKey, SHORTCUTS, wayOf } from '#lib/shortcuts.ts';
	import { keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import Loading from '#lib/components/Loading.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Tip from '#lib/components/Tip.svelte';

	// The pages of a document side by side, wrapping into rows: the zoom decides how many stand
	// in a row (`viewer/zoom.ts`). Ctrl or ⌘ with the wheel, a pinch, the buttons and the keys
	// + − 0 zoom around the pointer; a double click enlarges a page and goes back. `marks` are
	// drawn over the pages (boxes are fractions of a page), `reveal` scrolls to one, once the
	// pages stand when the file is still loading. What a page shows comes from `page`; `onshow`
	// tells when a page comes near the view, `onsettle` when
	// the zoom has come to rest, with the pages in view (to be drawn anew at their size);
	// `onpage` the page in the upper third of the view, as the toolbar counts it. `exchange` puts
	// other pages in place of these, the archive PDF for the original, where the reader stands.
	// Where the text of these pages stands, said by whoever shows the viewer (`text-hint.ts`).
	const uid = $props.id();
	const whereText = getContext<TextHint | undefined>(TEXT_HINT);
	const textHint = $derived(whereText?.() ?? null);

	let {
		sizes,
		missing,
		label,
		marks = [],
		loading = false,
		problem = null,
		onretry,
		note = null,
		start = null,
		page,
		end,
		onshow,
		onhide,
		onsettle,
		onpage
	}: {
		/** Each page's size at 100 %, in CSS pixels. */
		sizes: readonly PageSize[];
		/** The pages that cannot be shown, by their numbers: each says so in its place. */
		missing?: ReadonlySet<number>;
		label: string;
		marks?: readonly Mark[];
		loading?: boolean;
		/** Why there are no pages, or, above those that stand, no others. */
		problem?: string | null;
		/** Reads the pages again: "Erneut versuchen" below the problem. */
		onretry?: () => void;
		/** Said in the toolbar beside the page count. */
		note?: string | null;
		/** How it starts; else two pages in a row, one on a narrow screen. */
		start?: Layout | null;
		page: Snippet<[number]>;
		/** At the end of the toolbar (the switch of a pane). */
		end?: Snippet;
		onshow?: (number: number, node: HTMLElement) => void;
		/** A page left the view (and its margin). */
		onhide?: (number: number) => void;
		onsettle?: (pages: { number: number; node: HTMLElement }[]) => void;
		onpage?: (current: number, total: number) => void;
	} = $props();

	const NAMES: Record<Layout, { label: () => string; hint: () => string; icon: typeof File }> = {
		one: { label: m.pdf_layout_one, hint: m.pdf_layout_one_hint, icon: File },
		two: { label: m.pdf_layout_two, hint: m.pdf_layout_two_hint, icon: Columns2 },
		overview: { label: m.pdf_layout_overview, hint: m.pdf_layout_overview_hint, icon: LayoutGrid }
	};
	/** Narrower than this, a document starts with one page in a row. */
	const NARROW = 560;
	/** The zoom has come to rest when nothing changed it for this long. */
	const REST = 150;
	/** Moved by less than this, in pixels, a page stands still. */
	const STILL = 0.1;

	let container = $state<HTMLDivElement | null>(null);
	let zoom = $state(1);
	let layout = $state<Layout | null>('two');
	let current = $state(1);
	let last = $state(1);
	// Plain bookkeeping, nothing in the markup reads these.
	// The layout a second double click returns to.
	let back: Layout = 'two';
	let fitted = false;
	let width = 0;
	// A place to reveal that came before its page stood (the file still loading); revealed once
	// the first fit has laid the pages out.
	let wanted: Place | null = null;
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const nodes = new Map<number, HTMLElement>();
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const inView = new Set<number>();
	let observer: IntersectionObserver | null = null;
	let observed: Element | null | undefined;
	let resting: ReturnType<typeof setTimeout> | undefined;

	const widest = $derived(sizes.reduce((most, size) => Math.max(most, size.width), 1));
	$effect(() => onpage?.(current, sizes.length));

	function room(): Room {
		if (!container) return { width: 800, padding: 24, gap: 12 };
		const style = getComputedStyle(container);
		return {
			width: container.clientWidth,
			padding: parseFloat(style.paddingLeft) + parseFloat(style.paddingRight),
			gap: parseFloat(style.columnGap) || 0
		};
	}

	/** Whether the viewer scrolls itself: on narrow screens it is as tall as its pages, and the
	 * window scrolls. */
	function scrollsItself(): boolean {
		return !!container && container.scrollHeight > container.clientHeight + 1;
	}

	/** The visible part of the viewer, in client coordinates. */
	function view(): { left: number; top: number; width: number; bottom: number } {
		const rect = container!.getBoundingClientRect();
		return {
			left: rect.left,
			width: rect.width,
			top: Math.max(rect.top, 0),
			bottom: Math.min(rect.bottom, window.innerHeight)
		};
	}

	/** The middle of the view, a third down: where the buttons and keys zoom around. */
	function center(): Point {
		const seen = view();
		return { x: seen.left + seen.width / 2, y: seen.top + (seen.bottom - seen.top) / 3 };
	}

	// The first fit, once the pages and the room are known: two pages, one on a narrow screen.
	$effect(() => {
		if (!container || sizes.length === 0 || fitted) return;
		fitted = true;
		const first: Layout = start ?? (container.clientWidth < NARROW ? 'one' : 'two');
		layout = first;
		zoom = fitZoom(first, room(), widest);
		void tick().then(() => {
			observe();
			follow();
			if (wanted) reveal(wanted);
		});
	});

	/** The spot under `point`: on the page there, else on the page in view. */
	function anchorAt(point: Point): Anchor | null {
		const hit = document.elementFromPoint(point.x, point.y)?.closest<HTMLElement>('[data-page]');
		const number = hit && container?.contains(hit) ? Number(hit.dataset.page) : current;
		const node = nodes.get(number);
		return node ? anchorOn(number, node.getBoundingClientRect(), point) : null;
	}

	/** Zoom to `next` (within bounds), keeping the spot under `point` where it is. The layout
	 * is `chosen`, else the one the zoom reaches. */
	async function zoomTo(next: number, point: Point | null, chosen: Layout | null = null) {
		if (!container) return;
		const space = room();
		const anchor = point ? anchorAt(point) : null;
		zoom = bounded(next, space, widest);
		layout = chosen ?? layoutAt(zoom, space, widest);
		restSoon();
		if (anchor) await hold(anchor);
	}

	/** Once the pages stand anew, scroll so that the anchor's spot is under its point again. */
	async function hold(anchor: Anchor) {
		await tick();
		const node = nodes.get(anchor.page);
		if (!node || !container) return;
		const shift = shiftFor(anchor, node.getBoundingClientRect());
		// Where nothing moved, nothing scrolls: it would end a scrolling under way.
		if (Math.abs(shift.x) > STILL) container.scrollLeft += shift.x;
		if (Math.abs(shift.y) <= STILL) return;
		if (scrollsItself()) container.scrollTop += shift.y;
		else scrollOutside(shift.y, false);
	}

	/** Let `change` put other pages in place of these. A chosen layout keeps its number of pages,
	 * any other zoom the size of the page in view, and the spot in view stays where it is: the
	 * page's upper edge while it is to be seen. */
	export async function exchange(change: () => void) {
		const node = nodes.get(current);
		let anchor: Anchor | null = null;
		if (container && node) {
			const rect = node.getBoundingClientRect();
			const spot = center();
			if (rect.top >= view().top) spot.y = rect.top;
			anchor = anchorOn(current, rect, spot);
		}
		const across = () => (layout ? widest : sizes[Math.min(current, sizes.length) - 1].width);
		const before = sizes.length > 0 ? across() : 0;
		change();
		// None stand: the next ones start anew.
		if (sizes.length === 0) fitted = false;
		if (!fitted || !container || before === 0) return;
		const space = room();
		zoom = bounded((zoom * before) / across(), space, widest);
		layout ??= layoutAt(zoom, space, widest);
		restSoon();
		if (anchor) await hold(anchor);
	}

	/** Scroll by `top` where the viewer does not scroll itself: on a page the window, which
	 * scrolls the page with it (the document view on a phone); in a dialog (the Beam) the
	 * nearest part of it that scrolls, if any, never the page behind it. */
	function scrollOutside(top: number, smooth: boolean) {
		if (!container) return;
		const behavior = smooth ? scrollBehavior() : 'auto';
		const dialog = container.closest('[role="dialog"]');
		if (dialog) scrollerOf(container, dialog)?.scrollBy({ top, behavior });
		else window.scrollBy({ top, behavior });
	}

	function choose(next: Layout) {
		if (next !== 'one') back = next;
		void zoomTo(fitZoom(next, room(), widest), center(), next);
	}

	function enlarge(event: MouseEvent) {
		if (!(event.target as Element).closest('[data-page]')) return;
		const point = { x: event.clientX, y: event.clientY };
		if (layout === 'one') {
			void zoomTo(fitZoom(back, room(), widest), point, back);
		} else {
			back = layout ?? 'two';
			void zoomTo(fitZoom('one', room(), widest), point, 'one');
		}
	}

	// Its keys while it has the focus (`lib/shortcuts.ts`), not with Ctrl, ⌘ or Alt; `=` too, the
	// `+` without Shift of an English keyboard.
	function keydown(event: KeyboardEvent) {
		if (wayOf(event, SHORTCUTS.zoomIn) >= 0 || isKey(event, '=')) {
			void zoomTo(zoom * 1.25, center());
		} else if (wayOf(event, SHORTCUTS.zoomOut) >= 0) void zoomTo(zoom / 1.25, center());
		else if (wayOf(event, SHORTCUTS.twoPages) >= 0) choose('two');
	}

	/** The page shown in the upper third of the view: the first of its row. */
	function follow() {
		if (!container || sizes.length === 0) return;
		const seen = view();
		const line = seen.top + (seen.bottom - seen.top) / 3;
		const tops = sizes.map(
			(_, index) => nodes.get(index + 1)?.getBoundingClientRect().top ?? Infinity
		);
		({ first: current, last } = rowAt(tops, line));
	}

	/** Scroll so that the place stands in the upper third of the view, and in sight sideways. */
	export function reveal(place: Place) {
		const node = nodes.get(place.page);
		// Before the pages stand, the place waits for them.
		wanted = fitted && node ? null : place;
		if (!container || !node || !fitted) return;
		const box = place.boxes[0];
		const rect = node.getBoundingClientRect();
		const seen = view();
		const y = rect.top + (box?.y ?? 0) * rect.height;
		const x = rect.left + ((box?.x ?? 0) + (box?.width ?? 0) / 2) * rect.width;
		const left =
			container.scrollWidth > container.clientWidth + 1 ? x - (seen.left + seen.width / 2) : 0;
		if (scrollsItself()) {
			const top = y - (container.getBoundingClientRect().top + container.clientHeight / 3);
			container.scrollBy({ left, top, behavior: scrollBehavior() });
		} else {
			if (left) container.scrollBy({ left, behavior: scrollBehavior() });
			scrollOutside(y - window.innerHeight / 3, true);
		}
	}

	/** Watch which pages are near the view: in the viewer where it scrolls, else in the window. */
	function observe() {
		const root = scrollsItself() ? container : null;
		if (observer && root === observed) return;
		observer?.disconnect();
		observed = root;
		inView.clear();
		observer = new IntersectionObserver(seen, { root, rootMargin: '300px' });
		for (const node of nodes.values()) observer.observe(node);
	}

	function seen(entries: IntersectionObserverEntry[]) {
		for (const entry of entries) {
			const node = entry.target as HTMLElement;
			const number = Number(node.dataset.page);
			if (!entry.isIntersecting) {
				// Also for a page a new observer finds outside at once.
				inView.delete(number);
				onhide?.(number);
				continue;
			}
			inView.add(number);
			// While the zoom moves, the pages wait for it to rest.
			if (resting === undefined) onshow?.(number, node);
		}
	}

	function restSoon() {
		clearTimeout(resting);
		resting = setTimeout(() => {
			resting = undefined;
			observe();
			follow();
			const pages = [...inView].flatMap((number) => {
				const node = nodes.get(number);
				return node ? [{ number, node }] : [];
			});
			onsettle?.(pages);
		}, REST);
	}

	function watch(number: number): Attachment<HTMLElement> {
		return (node) => {
			node.dataset.page = String(number);
			nodes.set(number, node);
			observer?.observe(node);
			return () => {
				observer?.unobserve(node);
				nodes.delete(number);
				inView.delete(number);
			};
		};
	}

	// A wider or narrower viewer (window, panel): a chosen layout keeps its number of pages.
	function resized() {
		if (!container) return;
		const next = container.clientWidth;
		if (Math.abs(next - width) < 2) return;
		width = next;
		if (!fitted) return;
		const space = room();
		if (layout) zoom = fitZoom(layout, space, widest);
		else {
			zoom = bounded(zoom, space, widest);
			layout = layoutAt(zoom, space, widest);
		}
		restSoon();
	}

	onMount(() => {
		const watcher = new ResizeObserver(resized);
		if (container) {
			width = container.clientWidth;
			watcher.observe(container);
		}
		return () => {
			watcher.disconnect();
			clearTimeout(resting);
			observer?.disconnect();
		};
	});
</script>

<svelte:window onscroll={follow} />

<div
	class={cn(
		cardVariants({ size: 'flush' }),
		'flex min-h-0 flex-1 flex-col overflow-hidden bg-surface'
	)}
>
	<div
		role="toolbar"
		aria-label={m.pdf_toolbar()}
		class="@container flex flex-wrap items-center gap-x-2 gap-y-1 border-b bg-card px-3 py-2"
	>
		<IconButton
			onclick={() => zoomTo(zoom / 1.25, center())}
			label={m.pdf_zoom_out()}
			shortcut={SHORTCUTS.zoomOut}
		>
			<Minus aria-hidden="true" />
		</IconButton>
		<!-- The zoom as a button that resets it: what it does as tooltip, the percent as its face
		     and first in its name. -->
		<Tip text={m.pdf_zoom_reset()} shortcut={SHORTCUTS.twoPages}>
			{#snippet children(props)}
				<Button
					{...mergeProps(props, { onclick: () => choose('two') })}
					variant="ghost"
					class="min-w-14 px-2 tabular-nums"
					aria-label={m.pdf_zoom_reset_at({ percent: formatPercent(zoom) })}
					aria-keyshortcuts={keyshortcuts(SHORTCUTS.twoPages)}
				>
					{formatPercent(zoom)}
				</Button>
			{/snippet}
		</Tip>
		<IconButton
			onclick={() => zoomTo(zoom * 1.25, center())}
			label={m.pdf_zoom_in()}
			shortcut={SHORTCUTS.zoomIn}
		>
			<Plus aria-hidden="true" />
		</IconButton>
		<Separator orientation="vertical" class="mx-1 h-5 self-center" />
		<Segmented
			size="sm"
			names="@3xl"
			label={m.pdf_layouts()}
			value={layout ?? ''}
			options={LAYOUTS.map((entry) => ({
				value: entry,
				label: NAMES[entry].label(),
				hint: NAMES[entry].hint(),
				icon: NAMES[entry].icon
			}))}
			onchange={(next) => choose(next as Layout)}
		/>
		<span class="ml-auto text-sm text-muted-foreground">
			{#if note}{note} ·{/if}
			{last > current
				? m.pdf_pages({
						first: formatNumber(current),
						last: formatNumber(last),
						total: formatNumber(sizes.length)
					})
				: m.pdf_page({ current: formatNumber(current), total: formatNumber(sizes.length) })}
		</span>
		{@render end?.()}
	</div>
	{#if textHint}<span id="{uid}-text" class="sr-only">{textHint}</span>{/if}
	{#if problem && !loading && sizes.length > 0}
		<!-- Other pages did not come: those from before stay. -->
		<div class="border-b bg-card px-3 py-2"><LoadProblem {problem} {onretry} /></div>
	{/if}
	<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
	<div
		bind:this={container}
		role="document"
		tabindex="0"
		aria-label={label}
		aria-describedby={textHint ? `${uid}-text` : undefined}
		onkeydown={keydown}
		onscroll={follow}
		ondblclick={enlarge}
		{@attach zoomGestures({
			zoom: () => zoom,
			zoomTo: (next, point) => void zoomTo(next, point)
		})}
		class="justify-[safe_center] relative flex min-h-[24rem] flex-1 touch-pan-x touch-pan-y [scrollbar-gutter:stable] flex-wrap content-start gap-3 overflow-auto p-3"
	>
		{#if loading}
			<Loading class="w-full py-16 text-center" />
		{:else if problem && sizes.length === 0}
			<div class="w-full p-6"><LoadProblem {problem} {onretry} /></div>
		{:else}
			{#each sizes as size, index (index)}
				{const lost = $derived(missing?.has(index + 1))}
				{const place = $derived({
					current: formatNumber(index + 1),
					total: formatNumber(sizes.length)
				})}
				<!-- A page is an image of the document; its name says which one, or that it is missing. -->
				<div
					{@attach watch(index + 1)}
					role="img"
					aria-label={lost ? m.pdf_page_unreadable(place) : m.pdf_page(place)}
					class={cn('relative shrink-0 shadow-sm select-none', lost ? 'bg-secondary' : 'bg-white')}
					style:width={`${size.width * zoom}px`}
					style:height={`${size.height * zoom}px`}
				>
					{@render page(index + 1)}
					{#if lost}
						<p class="absolute inset-x-0 top-1/4 px-3 text-center text-sm text-muted-foreground">
							{m.pdf_page_unreadable(place)}
						</p>
					{/if}
					{#each marks.filter((mark) => mark.page === index + 1) as mark, markIndex (`${mark.key}-${markIndex}`)}
						{#each mark.boxes as box, boxIndex (boxIndex)}
							<div
								class={cn(
									'pointer-events-none absolute rounded-xs transition-shadow',
									mark.derived
										? 'bg-primary/10 outline-2 outline-offset-1 outline-primary outline-dashed'
										: 'bg-primary/20 ring-2 ring-primary',
									mark.pinned && 'shadow-pinned'
								)}
								data-mark={mark.derived ? 'derived' : 'found'}
								data-pinned={mark.pinned || undefined}
								style:left={`${box.x * 100}%`}
								style:top={`${box.y * 100}%`}
								style:width={`${box.width * 100}%`}
								style:height={`${box.height * 100}%`}
								aria-hidden="true"
							>
								{#if boxIndex === 0 && mark.label}
									<span
										class="absolute bottom-full left-0 mb-1 rounded-md bg-primary px-1.5 text-nano leading-4 font-semibold whitespace-nowrap text-primary-foreground"
									>
										{mark.label}
									</span>
								{/if}
							</div>
						{/each}
					{/each}
				</div>
			{/each}
		{/if}
	</div>
</div>
