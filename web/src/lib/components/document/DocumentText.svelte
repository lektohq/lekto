<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import Copy from '@lucide/svelte/icons/copy';
	import { tick, untrack, type Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import { copyText } from '#lib/clipboard.ts';
	import PaneHead from '#lib/components/document/PaneHead.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { events, onNodesOf } from '#lib/events.svelte.ts';
	import { latest } from '#lib/latest.ts';
	import { inUnits, pageRanges, quoteStretches, segmentsOf, type Stretch } from '#lib/facts.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import * as Card from '#lib/components/ui/card/index.ts';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';

	// What was read from the document: the text as it is set, in a fixed-pitch font with its
	// columns lined up, page by page; `marks` (what a fact points to) and `quotes` (those of the
	// fields) marked in it.
	// The text comes as soon as the document is parsed.
	let {
		documentId,
		vision = false,
		hasText = true,
		marks = [],
		quotes = [],
		end,
		onpage
	}: {
		documentId: string;
		/** The vision language model read the text (a person asked for it). */
		vision?: boolean;
		/** The document has its text: before, nothing is asked for (409). */
		hasText?: boolean;
		/** Spans in characters of the whole text. */
		marks?: readonly Stretch[];
		/** Passages to find in the text and mark there. */
		quotes?: readonly string[];
		/** At the end of the head: the pane's switch. */
		end?: Snippet;
		/** The page in the upper third of what is seen of the text, and how many there are. */
		onpage?: (current: number, total: number) => void;
	} = $props();

	// More than this is not shown (copying takes all of it).
	const MOST_TEXT = 2_000_000;

	let textBox = $state<HTMLDivElement | null>(null);
	let text = $state<string | null>(null);
	let total = $state(0);
	let problem = $state<string | null>(null);
	let loading = $state(true);

	type Piece = { text: string; total_length: number; next_offset: number | null };

	/** The text from the start, up to `most` characters, in pieces as large as the API gives
	 * them; with the total length. */
	async function readText(id: string, most: number): Promise<{ text: string; total: number }> {
		let offset: number | null = 0;
		let collected = '';
		let length = 0;
		while (offset !== null && collected.length < most) {
			const piece: Piece = await unwrap(
				api.GET('/api/v1/documents/{id}/text', {
					params: { path: { id }, query: { offset } }
				})
			);
			collected += piece.text;
			length = piece.total_length;
			offset = piece.next_offset;
		}
		return { text: collected, total: length };
	}

	// An answer overtaken by a later request (several events at once) must not replace the
	// current text.
	const begin = latest();
	async function loadText(id: string) {
		const current = begin();
		loading = true;
		try {
			const read = await readText(id, MOST_TEXT);
			if (!current()) return;
			text = read.text;
			total = read.total;
			problem = null;
		} catch (error) {
			if (!current()) return;
			// 409: not parsed yet; the next event brings the text.
			if (error instanceof ApiError && error.status === 409) text = null;
			else problem = describeError(error);
		} finally {
			if (current()) loading = false;
		}
	}

	// Another document empties the view; a new stream only reads it anew.
	let loadedFor = '';
	$effect(() => {
		const id = documentId;
		untrack(() => {
			if (loadedFor !== id || !hasText) {
				text = null;
				problem = null;
				loadedFor = id;
			}
		});
		if (!hasText) {
			begin(); // an answer still on its way is dropped
			loading = false;
			return;
		}
		void events.generation;
		void loadText(id);
		// The text is read by its node alone.
		return onNodesOf(id, () => void loadText(id), 'parse');
	});

	// The pages of the text: a form feed on a line of its own separates them.
	const pages = $derived((text ?? '').split(/\n?\f\n?/));
	const ranges = $derived(pageRanges(text ?? ''));
	const marked = $derived.by(() => {
		if (text === null) return [];
		const whole = text;
		return [...inUnits(whole, marks), ...quotes.flatMap((quote) => quoteStretches(whole, quote))];
	});

	// The page in the upper third of what is seen of the text, as the pages' viewer counts: the
	// text scrolls itself on a wide screen, with the window on a narrow one.
	let current = $state(1);
	function follow() {
		// Hidden (another tab of the page): it tells nothing.
		if (!textBox || textBox.checkVisibility?.() === false) return;
		const box = textBox.getBoundingClientRect();
		const top = Math.max(box.top, 0);
		const line = top + (Math.min(box.bottom, window.innerHeight) - top) / 3;
		let at = 1;
		for (const section of textBox.querySelectorAll<HTMLElement>('[data-page]')) {
			if (section.getBoundingClientRect().top > line) break;
			at = Number(section.dataset.page);
		}
		current = at;
	}
	$effect(() => {
		void pages;
		void tick().then(follow);
	});
	// Measured once a frame while scrolling.
	let frame = 0;
	function followSoon() {
		if (frame !== 0) return;
		frame = requestAnimationFrame(() => {
			frame = 0;
			follow();
		});
	}
	$effect(() => () => cancelAnimationFrame(frame));
	$effect(() => onpage?.(current, text === null ? 0 : pages.length));

	/** Scroll the first mark into view, once it is drawn. */
	export async function revealMark() {
		await tick();
		textBox?.querySelector('[data-mark]')?.scrollIntoView({ block: 'center' });
	}

	// Copying is the way out of the text (no download): all of it, also when
	// what is shown stops short.
	async function copy() {
		if (text === null) return;
		let whole = text;
		if (text.length < total) {
			try {
				whole = (await readText(documentId, Infinity)).text;
			} catch (error) {
				toast.error(describeError(error));
				return;
			}
		}
		await copyText(whole);
	}
</script>

<svelte:window onscroll={followSoon} />

<Card.Root
	as="section"
	size="flush"
	aria-label={m.view_text()}
	class="flex min-h-[32rem] min-w-0 flex-1 flex-col overflow-hidden lg:min-h-0"
>
	<PaneHead {end}>
		<span class="px-1 text-sm text-muted-foreground">
			{#if text !== null}
				{m.text_length({ characters: formatNumber(total) })}
				{#if vision}· {m.vision_read_by()}{/if}
			{/if}
		</span>
		<Button variant="ghost" size="sm" disabled={text === null} onclick={copy}>
			<Copy aria-hidden="true" />
			{m.content_copy()}
		</Button>
	</PaneHead>
	<!-- As set: no wrapping, the card scrolls sideways. -->
	<div bind:this={textBox} class="relative min-h-0 flex-1 overflow-auto" onscroll={followSoon}>
		{#if problem}
			<div class="p-6"><LoadProblem {problem} onretry={() => loadText(documentId)} /></div>
		{:else if text === null}
			<p class="p-6 text-sm text-muted-foreground">{loading ? m.loading() : m.text_none()}</p>
		{:else}
			{#each pages as page, index (index)}
				<!-- No region of its own. -->
				<div data-page={index + 1} class="px-7 py-6">
					{#if pages.length > 1}
						<Eyebrow class="mb-3">{m.content_page({ page: index + 1 })}</Eyebrow>
					{/if}
					<pre
						class="font-mono text-meta leading-relaxed whitespace-pre">{#if marked.length > 0}{#each segmentsOf(text, ranges[index], marked) as segment, at (at)}{#if segment.marked}<mark
										data-mark
										class="rounded-sm bg-primary/20 text-inherit ring-2 ring-primary"
										>{segment.text}</mark
									>{:else}{segment.text}{/if}{/each}{:else}{page}{/if}</pre>
				</div>
				{#if index < pages.length - 1}<hr class="border-muted" />{/if}
			{/each}
		{/if}
	</div>
</Card.Root>
