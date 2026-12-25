<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.
	import ArrowLeftRight from '@lucide/svelte/icons/arrow-left-right';
	import ScanEye from '@lucide/svelte/icons/scan-eye';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import FileOutput from '@lucide/svelte/icons/file-output';
	import FilePlus from '@lucide/svelte/icons/file-plus';
	import Redo2 from '@lucide/svelte/icons/redo-2';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import RotateCw from '@lucide/svelte/icons/rotate-cw';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import Undo2 from '@lucide/svelte/icons/undo-2';
	import { onDestroy, tick, untrack } from 'svelte';
	import { VERSION_ACCEPT } from '#lib/intake.ts';
	import { PageDrag } from '#lib/page-drag.svelte.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { apiError } from '#lib/api/problem.ts';
	import DocumentChoice from '#lib/components/document/DocumentChoice.svelte';
	import SelectionChooser from '#lib/components/SelectionChooser.svelte';
	import { forgetParts, showPages, type BeamPart } from '#lib/beam.svelte.ts';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import ChangeDialog from '#lib/components/ChangeDialog.svelte';
	import DetailList, { type DetailRow } from '#lib/components/DetailList.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import PageCut from '#lib/components/pages/PageCut.svelte';
	import PageImage from '#lib/components/pages/PageImage.svelte';
	import PageTile from '#lib/components/pages/PageTile.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import SidewaysRow from '#lib/components/SidewaysRow.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { pageImageHref } from '#lib/document-view.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { GRID_KEYS, nextTile } from '#lib/grid-keys.ts';
	import { quoted, formatNumber } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import type { Candidate, Mergeable } from '#lib/merge.ts';
	import { scrollBehavior } from '#lib/motion.ts';
	import {
		History,
		addPages,
		markOf,
		moveBy,
		moveTo,
		partRanges,
		partsOf,
		partsRequest,
		placesFor,
		remove,
		requestPlaces,
		sourcesOn,
		splitOff,
		startStack,
		toggleCut,
		turn,
		unchanged,
		type Stack,
		type Versions,
		TURNED,
		pageRange,
		summaryOf
	} from '#lib/page-edit.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';
	import { phone, phoneFrame } from '#lib/phone.svelte.ts';
	import { scrollerOf } from '#lib/scroller.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { unsaved } from '#lib/unsaved.svelte.ts';

	/** What was added: a file from the device, or another document (a merge). */
	type Source = { file: File } | { document: Mergeable };

	// "PDF bearbeiten" (web/DESIGN.md, "Page tile", "Page cut", "Page stack"; `POST
	// /documents/{id}/edit`): first the stack of the document's pages, to choose, turn, remove,
	// reorder (dragging, "Verschieben", or Ctrl + arrow), cut into parts and add the pages of a
	// file from the device or of another document to; then the parts, each replacing the document
	// or becoming a new one. With other documents' pages it merges them ("2 Dokumente
	// zusammenführen"): each page carries its document's letter, and one part (there must be one)
	// becomes the next version of the document chosen as "Neue Fassung von". "Übernehmen" first
	// says what becomes of each part, which pages go and what goes to the trash, in the dialog a
	// document's form asks with before saving (`ChangeDialog`); nothing is stored before it is
	// agreed to. Every result waits in the inbox.
	let {
		open = $bindable(false),
		document,
		mergeWith = [],
		onedited
	}: {
		open?: boolean;
		document: Mergeable;
		/** Documents whose pages are on the stack from the start (merging from the list). */
		mergeWith?: readonly Mergeable[];
		/** After the edit, with the document a part replaced (null: none, the document is gone). */
		onedited: (target: string | null) => void | Promise<void>;
	} = $props();

	let history = new History([]);
	let stack = $state<Stack>([]);
	let canUndo = $state(false);
	let canRedo = $state(false);
	let chosen = $state<ReadonlySet<string>>(new Set());
	let anchor: string | null = null;
	let focused = $state<string | null>(null);
	let step = $state<'pages' | 'parts'>('pages');
	let replacing = $state<number | null>(0);
	let sources = $state<Source[]>([]);
	let adding = $state(false);
	let picker = $state<HTMLInputElement | null>(null);
	let picking = $state(false);
	/** The document the part that replaces makes the next version of, in a merge. */
	let target = $state('');
	let grid = $state<HTMLElement | null>(null);
	/** The versions each document on the stack has, once known (for the number of the next). */
	let versions = $state<Record<string, Versions>>({});
	/** The file of each document its pages on the stack are of: the API refuses to take them from
	 * another it has by now. */
	let originals: Record<string, string> = {};
	/** Asking for the place the chosen pages go to, and that place. */
	let placing = $state(false);
	let destination = $state('0');
	/** The summary "Übernehmen" asks with. */
	let confirming = $state(false);
	/** The edit is on its way: the work on the stack is no longer only here. */
	let applying = $state(false);
	// Who left while the edit was on its way hears of it from a toast only.
	const here = stillHere(() => document.id);
	/** Counts the stacks: what was asked for one laid aside since is dropped. */
	const lay = latest();
	let current = lay();

	/** The pages the document had as the stack was laid. */
	let count = $state(0);
	const parts = $derived(partsOf(stack));
	const ranges = $derived(partRanges(stack));
	/** The added sources with a page on the stack: one undone or emptied is no part of the edit
	 * (a document of it is not merged, and can be chosen again). */
	const used = $derived(sourcesOn(stack));
	const files = $derived(
		sources.flatMap((source, index) =>
			'file' in source && used.has(index + 1) ? [source.file] : []
		)
	);
	const others = $derived(
		sources.flatMap((source, index) =>
			'document' in source && used.has(index + 1) ? [source.document] : []
		)
	);
	/** The documents whose pages are on the stack (A, B, …): a merge with more than one. */
	const documents = $derived([document, ...others]);
	const merging = $derived(others.length > 0);
	const nothing = $derived(stack.length === 0 || (!merging && unchanged(stack, count)));
	const stop = $derived(
		focused && stack.some((page) => page.key === focused) ? focused : (stack[0]?.key ?? null)
	);
	const title = $derived(
		merging
			? m.merge_title({ count: formatNumber(documents.length) })
			: m.page_edit_title({ title: document.title })
	);

	let shown = false;
	$effect(() => {
		if (open && !shown) untrack(reset);
		shown = open;
	});

	function reset() {
		current = lay();
		adding = false;
		count = document.page_count ?? 0;
		let start = startStack(count, (page) => pageImageHref(document.id, page));
		mergeWith.forEach((other, index) => {
			start = addPages(start, index + 1, imagesOf(other), null);
		});
		history = new History(start);
		chosen = new Set();
		anchor = null;
		focused = null;
		step = 'pages';
		replacing = 0;
		sources = mergeWith.map((other) => ({ document: other }));
		target = document.id;
		versions = {};
		originals = {};
		confirming = false;
		sync();
		for (const item of [document, ...mergeWith]) join(item);
	}

	/** A document's pages come on the stack: its file now, and its versions. */
	function join({ id, sha256 }: Mergeable) {
		originals[id] = sha256;
		const still = current;
		void api
			.GET('/api/v1/documents/{id}/files', { params: { path: { id } } })
			.then(({ data }) => {
				if (!data || !still()) return;
				const last = Math.max(1, ...data.versions.map((version) => version.number));
				versions = { ...versions, [id]: { count: data.versions.length, last } };
			})
			.catch(() => {});
	}

	function sync() {
		stack = history.current;
		canUndo = history.canUndo;
		canRedo = history.canRedo;
		const there = new Set(stack.map((page) => page.key));
		if ([...chosen].some((key) => !there.has(key))) {
			chosen = new Set([...chosen].filter((key) => there.has(key)));
		}
	}

	function change(next: Stack) {
		history.push(next);
		sync();
	}

	function undo() {
		history.undo();
		sync();
	}

	function redo() {
		history.redo();
		sync();
	}

	const place = (key: string) => stack.findIndex((page) => page.key === key);

	function chooseAll() {
		chosen = new Set(stack.map((page) => page.key));
	}

	// --- the Beam: the parts as they are to be, before anything is stored -----------------------

	/** The parts for the Beam (`showPages`): each its pages, turned; in the second step what it
	 * becomes. */
	function beamParts(): BeamPart[] {
		return parts.map((part, index) => {
			const becomes =
				step === 'parts' ? (replacing === index ? m.page_edit_version() : m.page_edit_new()) : null;
			return {
				title: m.page_edit_part({ number: String(index + 1) }),
				meta: [pageRange(...ranges[index]), becomes].filter(Boolean).join(' · '),
				pages: part.map((page) => ({ src: page.image, turn: page.rotate }))
			};
		});
	}

	/** Show the page at `place` (from 0) of the stack in the Beam, among the parts. */
	function showPage(place: number) {
		let before = 0;
		const index = parts.findIndex((part) => {
			if (place < before + part.length) return true;
			before += part.length;
			return false;
		});
		showPages(beamParts(), Math.max(index, 0), title, place - before + 1);
	}

	function choose(key: string, range: boolean) {
		if (range && anchor !== null && place(anchor) >= 0) {
			const [from, to] = [place(anchor), place(key)].sort((a, b) => a - b);
			const span = stack.slice(from, to + 1).map((page) => page.key);
			chosen = new Set([...chosen, ...span]);
		} else {
			chosen = new Set(
				chosen.has(key) ? [...chosen].filter((item) => item !== key) : [...chosen, key]
			);
			anchor = key;
		}
		focused = key;
	}

	function act(make: (stack: Stack, keys: ReadonlySet<string>) => Stack, keep = true) {
		change(make(stack, chosen));
		if (!keep) chosen = new Set();
	}

	/** Turning the chosen pages: by its icon, on a phone with a word below. */
	const TURNS = [
		{ by: -90, icon: RotateCcw, label: m.page_edit_turn_left, short: m.page_edit_left_short },
		{ by: 90, icon: RotateCw, label: m.page_edit_turn_right, short: m.page_edit_right_short }
	] as const;

	// --- moving the chosen pages without dragging: by one place, or to one of them -------------

	const toFront = $derived(moveBy(stack, chosen, -1));
	const toEnd = $derived(moveBy(stack, chosen, 1));
	const places = $derived(
		placesFor(stack, chosen).map(({ at, after }) => ({
			value: String(at),
			label:
				after === null ? m.page_edit_move_start() : m.page_edit_move_after({ page: String(after) })
		}))
	);

	/** The stack with the chosen pages moved, the first of them in view. */
	async function moved(next: Stack | null) {
		if (!next) return;
		change(next);
		await tick();
		boxes()
			[stack.findIndex((page) => chosen.has(page.key))]?.closest('[data-page-tile]')
			?.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() });
	}

	// --- the keyboard: one tab stop, the arrows move it, Ctrl + arrow moves the page ---------

	function boxes(): HTMLInputElement[] {
		return [...(grid?.querySelectorAll<HTMLInputElement>('[data-page-tile] input') ?? [])];
	}

	async function focusPage(key: string) {
		focused = key;
		await tick();
		boxes()[place(key)]?.focus();
	}

	function keydown(event: KeyboardEvent, index: number) {
		const key = stack[index].key;
		if (event.key.toLowerCase() === 'b' && !event.ctrlKey && !event.metaKey && !event.altKey) {
			event.preventDefault();
			showPage(index);
			return;
		}
		if (event.key === 'Enter' && !event.ctrlKey && !event.metaKey) {
			// A cut after this page; never the form's submit, which ⌘↵ presses.
			event.preventDefault();
			if (index < stack.length - 1) change(toggleCut(stack, index + 1));
			return;
		}
		if (!GRID_KEYS.has(event.key)) return;
		event.preventDefault();
		const moving = event.ctrlKey || event.metaKey;
		const rects = boxes().map((box) => box.closest('[data-page-tile]')!.getBoundingClientRect());
		const target = nextTile(event.key, index, rects, moving);
		if (target === null) return;
		if (moving) change(moveTo(stack, new Set([key]), target));
		void focusPage(moving ? key : stack[target].key);
	}

	// --- moving by dragging: a mouse at once, a finger after resting on the page ---------------

	const drag = new PageDrag({
		tiles: () => [...(grid?.querySelectorAll('[data-page-tile]') ?? [])],
		scroller: () => grid && scrollerOf(grid),
		with: (key) => (chosen.has(key) ? chosen : new Set([key])),
		move: (keys, at) => {
			const before = stack.slice(0, at).filter((page) => !keys.has(page.key)).length;
			change(moveTo(stack, keys, before));
		},
		choose: (key) => choose(key, false)
	});

	// Closed in the middle of a press: the window's listeners and the timer go with the editor.
	onDestroy(drag.release);
	// Closed: the parts it showed in the Beam, an added file's images among them, go too, and the
	// pages of a file still being read come on no stack.
	onChange(
		() => open,
		(now) => now || layAside()
	);
	onDestroy(layAside);

	function layAside() {
		forgetParts();
		lay();
	}

	// A finger that rested moves the page instead of scrolling the dialog.
	$effect(() => {
		const element = grid;
		if (!element) return;
		const hold = (event: TouchEvent) => {
			if (drag.armed) event.preventDefault();
		};
		element.addEventListener('touchmove', hold, { passive: false });
		return () => element.removeEventListener('touchmove', hold);
	});

	// --- adding the pages of a file -------------------------------------------------------------

	async function add(file: File) {
		const still = current;
		adding = true;
		try {
			const form = new FormData();
			form.append('file', file, file.name);
			const { data, error, response } = await api.POST('/api/v1/documents/{id}/edit/pages', {
				params: { path: { id: document.id } },
				// The generated type wants a string for the file; the form carries the binary.
				body: { file: '' },
				bodySerializer: () => form
			});
			if (!data) throw await apiError(response, error);
			if (!still()) return;
			put({ file }, data.pages);
			toast.success(m.page_edit_added({ count: formatNumber(data.pages.length), file: file.name }));
		} catch (problem) {
			if (still()) toast.error(describeError(problem));
		} finally {
			if (still()) adding = false;
		}
	}

	/** The pages of another document joined to the stack (a merge). */
	function addDocument(other: Candidate) {
		put({ document: other }, imagesOf(other));
		join(other);
	}

	/** The pages of `source` put after the last chosen page (at the end without one), chosen. */
	function put(source: Source, images: readonly string[]) {
		sources = [...sources, source];
		const number = sources.length;
		const last = stack.reduce((at, page, index) => (chosen.has(page.key) ? index : at), -1);
		change(addPages(stack, number, images, last >= 0 ? last : null));
		chosen = new Set(images.map((_, index) => `${number}:${index + 1}`));
	}

	function imagesOf(other: Mergeable): string[] {
		return Array.from({ length: other.page_count ?? 0 }, (_, index) =>
			pageImageHref(other.id, index + 1)
		);
	}

	/** The document a page of the stack comes from; null for a file's. */
	function documentOf(source: number): Mergeable | null {
		if (source === 0) return document;
		const added = sources[source - 1];
		return added && 'document' in added ? added.document : null;
	}

	/** The letter of the document a page comes from, in a merge. */
	function markFor(source: number): string | undefined {
		const from = merging ? documentOf(source) : null;
		return from ? markOf(documents.indexOf(from)) : undefined;
	}

	/** The name of a page's box in a merge: its place and its document. */
	function nameFor(source: number, place: number): string | undefined {
		const from = merging ? documentOf(source) : null;
		return from ? m.page_edit_page_from({ page: String(place), title: from.title }) : undefined;
	}

	// --- the steps --------------------------------------------------------------------------------

	async function submit() {
		if (step === 'pages') {
			if (replacing !== null && replacing >= parts.length) replacing = 0;
			// A document whose pages left the stack is merged no more, nor continued.
			if (!documents.some((item) => item.id === target)) target = document.id;
			step = 'parts';
			return;
		}
		confirming = true;
	}

	/** What the summary's "Übernehmen" does: the edit. */
	async function apply() {
		const still = here();
		applying = true;
		try {
			// Where the document goes, what is typed in its form goes with it: asked before.
			const goes = replacing === null || (merging && target !== document.id);
			if (goes) await unsaved.before(() => send(still));
			else await send(still);
		} catch (problem) {
			if (still()) throw problem;
			reportError(problem);
		} finally {
			applying = false;
		}
	}

	async function send(still: () => boolean) {
		const form = new FormData();
		const place = requestPlaces(
			sources.map((source) => 'file' in source),
			used
		);
		form.append('parts', JSON.stringify(partsRequest(stack, replacing, place)));
		for (const file of files) form.append('files', file, file.name);
		const read = documents.map(({ id }) => [id, originals[id]]);
		form.append('originals', JSON.stringify(Object.fromEntries(read)));
		if (merging) {
			form.append('documents', JSON.stringify(others.map((other) => other.id)));
			if (target !== document.id) form.append('target', target);
		}
		const { data, error, response } = await api.POST('/api/v1/documents/{id}/edit', {
			params: { path: { id: document.id } },
			body: { parts: '' },
			bodySerializer: () => form
		});
		if (!data) throw await apiError(response, error);
		toast.success(data.merged.length > 0 ? m.merge_done() : m.page_edit_done());
		if (!still()) return;
		open = false;
		await onedited(replacing === null ? null : merging ? target : document.id);
	}

	const selected = $derived(
		chosen.size === 0
			? m.page_edit_none()
			: chosen.size === 1
				? m.page_edit_chosen_one()
				: m.page_edit_chosen({ count: formatNumber(chosen.size) })
	);
	const pagesOf = (number: number) =>
		number === 1 ? m.page_edit_pages_one() : m.page_edit_pages({ count: formatNumber(number) });
	const pageCount = $derived(pagesOf(stack.length));
	const partCount = $derived(
		parts.length === 1
			? m.page_edit_parts_one()
			: m.page_edit_parts_count({ count: formatNumber(parts.length) })
	);
	/** What a part becomes and what goes to the trash, in the question before applying. */
	const summary = $derived(summaryOf(documents, { target, replacing, versions }));
	/** The pages of the documents that are in no part. */
	const removed = $derived(
		others.reduce((sum, other) => sum + (other.page_count ?? 0), count) -
			stack.filter((page) => documentOf(page.source)).length
	);
	/** The question before applying: a row per part, then the pages removed and what goes to the
	 * trash. */
	const changes = $derived<DetailRow[]>([
		...parts.map((_, index): DetailRow => [
			`${m.page_edit_part({ number: String(index + 1) })} · ${pageRange(...ranges[index])}`,
			becoming,
			String(index)
		]),
		...(removed > 0 ? [[m.page_edit_removed(), left] as DetailRow] : []),
		...(summary.gone ? [[m.page_edit_to_trash(), gone] as DetailRow] : [])
	]);
	const runs = $derived(
		parts.length === 1
			? m.page_edit_inbox_one()
			: parts.length === 2
				? m.page_edit_inbox_two()
				: m.page_edit_inbox()
	);

	const targets = $derived(
		documents.map((item, index) => ({
			value: item.id,
			label: m.page_edit_source({ mark: markOf(index), title: item.title })
		}))
	);
</script>

{#snippet pageActions()}
	{@const size = phone.current ? 'stack' : 'sm'}
	{@const none = chosen.size === 0}
	{#each TURNS as { by, icon: Icon, label, short } (by)}
		{@const props = {
			variant: 'outline',
			disabled: none,
			onclick: () => act((s, k) => turn(s, k, by))
		} as const}
		{#if phone.current}
			<Button type="button" {...props} {size} aria-label={label()}>
				<Icon aria-hidden="true" />
				{short()}
			</Button>
		{:else}
			<IconButton {...props} size="sm" label={label()}>
				<Icon aria-hidden="true" />
			</IconButton>
		{/if}
	{/each}
	<DropdownMenu.Root>
		<DropdownMenu.Trigger disabled={none}>
			{#snippet child({ props })}
				<Button {...props} type="button" variant="outline" {size}>
					<ArrowLeftRight aria-hidden="true" />
					{m.page_edit_move()}
					{#if !phone.current}<ChevronDown aria-hidden="true" />{/if}
				</Button>
			{/snippet}
		</DropdownMenu.Trigger>
		<DropdownMenu.Content align="start">
			<DropdownMenu.Item disabled={!toFront} onSelect={() => moved(toFront)}>
				{m.page_edit_move_front()}
			</DropdownMenu.Item>
			<DropdownMenu.Item disabled={!toEnd} onSelect={() => moved(toEnd)}>
				{m.page_edit_move_back()}
			</DropdownMenu.Item>
			<DropdownMenu.Item
				disabled={chosen.size === stack.length}
				onSelect={() => {
					destination = places[0].value;
					placing = true;
				}}
			>
				{m.page_edit_move_to()}
			</DropdownMenu.Item>
		</DropdownMenu.Content>
	</DropdownMenu.Root>
	<Button type="button" variant="outline" {size} disabled={none} onclick={() => act(remove, false)}>
		<Trash2 aria-hidden="true" />
		{m.page_edit_remove()}
	</Button>
	<Button
		type="button"
		variant="outline"
		{size}
		disabled={none}
		onclick={() => act(splitOff, false)}
	>
		<FileOutput aria-hidden="true" />
		{m.page_edit_split_short()}
	</Button>
{/snippet}

{#snippet bar()}
	<!-- As the documents list's (web/DESIGN.md, "Choosing many"): "Auswählen" before the count,
	the tools after it, nothing that comes or goes as the choice changes. -->
	<SelectionBar
		count={selected}
		inDialog
		lead={phone.current ? undefined : chooser}
		trail={phone.current ? chooser : undefined}
	>
		{#snippet actions()}
			{#if phone.current}
				<!-- Each as wide as its word asks; what does not fit on the narrowest goes below. -->
				<div class="flex flex-wrap gap-1.5 *:grow">{@render pageActions()}</div>
			{:else}
				{@render pageActions()}
			{/if}
		{/snippet}
	</SelectionBar>
{/snippet}

{#snippet chooser()}
	<SelectionChooser disabled={stack.length === 0}>
		<DropdownMenu.Item disabled={chosen.size === stack.length} onSelect={chooseAll}>
			{m.page_edit_select_all()}
		</DropdownMenu.Item>
		<DropdownMenu.Item disabled={chosen.size === 0} onSelect={() => (chosen = new Set())}>
			{m.bulk_select_none()}
		</DropdownMenu.Item>
	</SelectionChooser>
{/snippet}

{#snippet tools()}
	<div class="flex items-center gap-2">
		{#if !phone.current}{@render partsRow('flex-1')}{/if}
		<DropdownMenu.Root>
			<DropdownMenu.Trigger disabled={adding}>
				{#snippet child({ props })}
					<Button
						{...props}
						type="button"
						variant="outline"
						size={phone.current ? 'default' : 'sm'}
					>
						<FilePlus aria-hidden="true" />
						{m.page_edit_add()}
						<ChevronDown aria-hidden="true" />
					</Button>
				{/snippet}
			</DropdownMenu.Trigger>
			<DropdownMenu.Content align="end" class="w-56">
				<DropdownMenu.Item onSelect={() => picker?.click()}>
					{m.page_edit_add_file()}
				</DropdownMenu.Item>
				<DropdownMenu.Item onSelect={() => (picking = true)}>
					{m.page_edit_add_document()}
				</DropdownMenu.Item>
			</DropdownMenu.Content>
		</DropdownMenu.Root>
		{#if phone.current}<span class="flex-1"></span>{/if}
		<input
			bind:this={picker}
			type="file"
			accept={VERSION_ACCEPT}
			class="hidden"
			aria-hidden="true"
			tabindex="-1"
			onchange={(event) => {
				const file = event.currentTarget.files?.[0];
				event.currentTarget.value = '';
				if (file) void add(file);
			}}
		/>
		<IconButton
			size={phone.current ? 'default' : 'sm'}
			label={m.page_edit_undo()}
			disabled={!canUndo}
			onclick={undo}
		>
			<Undo2 aria-hidden="true" />
		</IconButton>
		<IconButton
			size={phone.current ? 'default' : 'sm'}
			label={m.page_edit_redo()}
			disabled={!canRedo}
			onclick={redo}
		>
			<Redo2 aria-hidden="true" />
		</IconButton>
	</div>
	{#if merging}
		<SidewaysRow label={m.page_edit_sources()}>
			<span class="mr-1 text-meta text-muted-foreground">{m.page_edit_sources()}</span>
			{#each documents as item, index (item.id)}
				<Badge variant="outline">
					{m.page_edit_source({ mark: markOf(index), title: item.title })}
				</Badge>
			{/each}
		</SidewaysRow>
	{/if}
	{#if phone.current}{@render partsRow()}{:else}{@render bar()}{/if}
{/snippet}

<!-- In the frame of a phone the number of pages stands here, not under the title. -->
{#snippet partsRow(className?: string)}
	<SidewaysRow label={m.page_edit_parts()} class={className}>
		{#if phoneFrame.current}
			<span class="mr-1 text-meta text-muted-foreground">{pageCount}</span>
		{/if}
		{#each ranges as range, index (index)}
			<Badge variant="muted">
				{m.page_edit_part({ number: String(index + 1) })} · {pageRange(...range)}
			</Badge>
		{/each}
	</SidewaysRow>
{/snippet}

{#snippet phoneBottom()}
	{#if chosen.size > 0}
		{@render bar()}
	{:else}
		<p
			class="border-t bg-card px-4 pt-3 pb-[max(1rem,calc(env(safe-area-inset-bottom)+0.5rem))] text-sm text-muted-foreground"
		>
			{m.page_edit_phone_hint()}
		</p>
	{/if}
{/snippet}

<EditorShell
	bind:open
	{title}
	shortTitle={merging ? m.merge_short() : m.page_edit_short()}
	description={step === 'parts'
		? m.page_edit_parts_hint()
		: phoneFrame.current
			? undefined
			: `${pageCount} · ${partCount}`}
	size="xl"
	fixed
	stay
	back={step === 'parts' ? () => (step = 'pages') : undefined}
	submitLabel={step === 'pages'
		? parts.length === 1
			? m.page_edit_next()
			: m.page_edit_next_parts({ count: formatNumber(parts.length) })
		: m.page_edit_apply()}
	shortSubmitLabel={step === 'pages' ? m.page_edit_next() : m.page_edit_apply()}
	disabled={nothing || adding || (step === 'parts' && merging && replacing === null)}
	action={submit}
	top={step === 'pages' ? tools : undefined}
	bottom={step === 'pages' && phone.current ? phoneBottom : undefined}
	footNote={step === 'pages' ? m.page_edit_keys() : undefined}
	dirty={canUndo && !applying}
>
	{#if step === 'pages'}
		<!-- The clicks after a move or a long press are swallowed before the tiles see them. -->
		<div
			bind:this={grid}
			role="group"
			aria-label={m.page_edit_stack()}
			class="flex flex-wrap items-stretch gap-y-3"
			onclickcapture={(event) => {
				if (drag.swallows) {
					event.preventDefault();
					event.stopPropagation();
				}
			}}
		>
			{#each stack as page, index (page.key)}
				<div class="flex">
					<PageTile
						image={page.image}
						rotate={page.rotate}
						label={m.page_edit_page({ page: String(index + 1) })}
						mark={markFor(page.source)}
						name={nameFor(page.source, index + 1)}
						chosen={chosen.has(page.key)}
						ghost={drag.moving?.keys.has(page.key) ?? false}
						tabindex={page.key === stop ? 0 : -1}
						onchoose={(range) => choose(page.key, range)}
						onview={() => showPage(index)}
						onkeydown={(event) => keydown(event, index)}
						onfocus={() => (focused = page.key)}
						onpointerdown={(event) => drag.start(event, page.key)}
						oncontextmenu={(event) => {
							if (drag.touched) event.preventDefault();
						}}
					/>
					{#if index < stack.length - 1}
						<PageCut
							after={index + 1}
							cut={stack[index + 1].cut}
							target={drag.moving?.at === index + 1}
							ontoggle={() => change(toggleCut(stack, index + 1))}
						/>
					{/if}
				</div>
			{/each}
		</div>
	{:else}
		{#if merging}
			<Field.Field class="max-w-md">
				<Field.Label for="merge-target">{m.merge_target()}</Field.Label>
				<Select id="merge-target" bind:value={target} options={targets} />
				<Field.Description>{m.merge_target_hint()}</Field.Description>
			</Field.Field>
		{/if}
		{#each parts as part, index (index)}
			<Card.Root
				size="row"
				class={phone.current ? 'flex flex-col gap-3' : 'flex items-center gap-3'}
			>
				<!-- The part is the button that shows it in the Beam, as a card of a list is; the eye
				at its end says so. -->
				<button
					type="button"
					class="flex min-w-0 flex-1 items-center gap-3.5 rounded-lg text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
					aria-label={m.beam_open_named({ title: m.page_edit_part({ number: String(index + 1) }) })}
					onclick={() => showPages(beamParts(), index, title)}
				>
					<span class="relative h-15 w-13 shrink-0" aria-hidden="true">
						{#if part[1]}
							<PageImage
								src={part[1].image}
								class={cn(
									'absolute top-0 left-2.5 h-14 w-10 rounded-sm border bg-card object-cover',
									TURNED[part[1].rotate]
								)}
							/>
						{/if}
						<PageImage
							src={part[0].image}
							class={cn(
								'absolute top-1 left-0 h-14 w-10 rounded-sm border bg-card object-cover',
								TURNED[part[0].rotate]
							)}
						/>
					</span>
					<span class="flex min-w-0 flex-1 flex-col gap-0.5">
						<span class="font-semibold">{m.page_edit_part({ number: String(index + 1) })}</span>
						<span class="text-sm text-muted-foreground">{pageRange(...ranges[index])}</span>
					</span>
					<span
						class="grid size-9 shrink-0 place-items-center rounded-full border bg-panel text-brand"
						aria-hidden="true"
					>
						<ScanEye class="size-4" />
					</span>
				</button>
				<Segmented
					size="sm"
					equal={phone.current}
					class={phone.current ? 'w-full' : ''}
					label={m.page_edit_part({ number: String(index + 1) })}
					value={replacing === index ? 'replace' : 'new'}
					options={[
						{ value: 'replace', label: m.page_edit_version() },
						{ value: 'new', label: m.page_edit_new() }
					]}
					onchange={(value) => {
						if (value === 'replace') replacing = index;
						else if (replacing === index) replacing = null;
					}}
				/>
			</Card.Root>
		{/each}
		<!-- What becomes of the parts the summary says (nothing twice); here only
		why "Übernehmen" waits. -->
		{#if merging && replacing === null}
			<Alert.Root variant="note">
				<Alert.Description>{m.merge_needs_target()}</Alert.Description>
			</Alert.Root>
		{/if}
	{/if}
</EditorShell>

{#snippet becoming(key: string)}
	{@const index = Number(key)}
	<span class="block">{summary.becomes(index)}</span>
	{#if replacing === index}
		<span class="block text-muted-foreground">{m.page_edit_kept_decisions()}</span>
	{/if}
{/snippet}

{#snippet left()}
	<span class="block">{pagesOf(removed)}</span>
	{#if replacing !== null}
		<span class="block text-muted-foreground">
			{removed === 1 ? m.page_edit_removed_kept_one() : m.page_edit_removed_kept()}
		</span>
	{/if}
{/snippet}

{#snippet gone()}
	<!-- Struck through in red, as a removed tag in the question before saving a document. -->
	<span class="flex flex-wrap gap-x-2">
		<!-- Keyed by place, not by title. -->
		{#each summary.gone?.titles ?? [] as title, index (index)}
			<span class="text-destructive line-through">{quoted(title)}</span>
		{/each}
	</span>
	<span class="block text-muted-foreground">{summary.gone?.line}</span>
{/snippet}

<!-- "Übernehmen" asks first, in the window a document's form asks with before saving; red
where the original is lost. -->
<ChangeDialog
	bind:open={confirming}
	description={m.page_edit_preview_hint()}
	submitLabel={m.page_edit_apply()}
	destructive={!merging && replacing === null}
	action={apply}
>
	<div class="flex flex-col gap-4">
		<DetailList rows={changes} />
		<p class="border-t pt-3 text-sm text-muted-foreground">{runs}</p>
	</div>
</ChangeDialog>

<DocumentChoice bind:open={picking} there={documents.map((item) => item.id)} onpick={addDocument} />

<FormDialog
	bind:open={placing}
	size="sm"
	title={chosen.size === 1
		? m.page_edit_move_title_one()
		: m.page_edit_move_title({ count: formatNumber(chosen.size) })}
	submitLabel={m.page_edit_move()}
	action={() => moved(moveTo(stack, chosen, Number(destination)))}
>
	<Field.Field>
		<Field.Label for="page-place">{m.page_edit_move_where()}</Field.Label>
		<Select id="page-place" bind:value={destination} options={places} />
	</Field.Field>
</FormDialog>
