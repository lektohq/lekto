<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import { setContext, untrack } from 'svelte';
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import X from '@lucide/svelte/icons/x';
	import { toast } from 'svelte-sonner';
	import { shortened } from '#lib/characters.ts';
	import { fieldId } from '#lib/check-fields.ts';
	import { documentHref } from '#lib/addresses.ts';
	import { TEXT_HINT, type TextHint } from '#lib/viewer/text-hint.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import {
		beamCount,
		beamTo,
		closeBeam,
		leaveBeam,
		partsOf,
		type BeamSource,
		type ValueSource
	} from '#lib/beam.svelte.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import Stepper from '#lib/components/Stepper.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import DocumentPages from '#lib/components/document/DocumentPages.svelte';
	import PageImages from '#lib/components/document/PageImages.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Sheet from '#lib/components/ui/sheet/index.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import { marksOf, type Mark, marksAt, BEAM_REVEAL_WAIT } from '#lib/document-view.ts';
	import { entryState } from '#lib/entry-state.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { kindLabel } from '#lib/identifiers.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { jumpTo } from '#lib/way-back.ts';

	// The Beam (web/DESIGN.md, "Beam"): a document's pages in a sheet from the right, 640 px on
	// a desktop and the whole screen on a phone, over the place it was opened from, a dialog
	// included. It only shows: a head with the title, contact, type and date, the documents to
	// page through (arrows, ← →), the pages as the document view shows them (the archive PDF, the
	// page images until it exists) and zoomed alike, and "Dokument öffnen", which jumps there
	// with the way back to here. Its state is the history entry's
	// (`beam.svelte.ts`): the back button closes it, a reload brings it back. A document that is
	// gone or out of reach closes it, and a toast says why. With a `source` it marks each place
	// the value stands, the fact's own with a halo and its kind, and scrolls there; it pages
	// through the places ("Fundstelle 2 von 5"). With `fact` it marks a value in each document
	// it pages through (a relation's shared number). From the inbox (`review`) it marks the quotes
	// of the fields that keep each document there, each with the field's name; from a rule's
	// preview (`rule`) where its text conditions hit, each with its text; from a search
	// (`search`) where its words stand, the best place with a halo, and, where the meaning alone
	// found it, that the words are not in its text. It never looks for a value itself: the places
	// come from the endpoint that names them.
	type Document = components['schemas']['DocumentDetails'];
	type PlaceOut = components['schemas']['PlaceOut'];
	type Check = components['schemas']['FieldCheckOut'];
	type TextHit = components['schemas']['TextHitOut'];
	type SearchPlaces = components['schemas']['SearchPlacesOut'];

	/** How much of a condition's text a mark takes as its label: one short line. */
	const MAX_LABEL = 24;

	const beam = $derived(entryState().beam ?? null);
	const id = $derived(beam ? (beam.ids[beam.index] ?? null) : null);
	// The parts of an edit before they are stored (`showPages`), in place of documents: the same
	// head, paging and viewer, their pages as they are to be, and nothing to open.
	const parts = $derived(beam?.parts ? partsOf(beam.parts) : null);
	const part = $derived(parts && beam ? (parts[beam.index] ?? null) : null);
	let partPages = $state<PageImages | null>(null);
	// The Beam only shows (web/DESIGN.md, "Beam"): for the text of a document's pages it points
	// a screen reader to the document view. The pages of a stack being cut have no such view.
	setContext<TextHint>(TEXT_HINT, () => (part ? null : m.pages_text_hint_beam()));
	// The document read last; the sheet shows it while it is the one asked for (`asked`).
	let document = $state<Document | null>(null);
	// The id of the document asked for: the one stepped to (one held from before shows at once);
	// none from the opening until the first one is read; kept while the sheet closes.
	let asked = $state<string | null>(null);
	let wasOpen = false;
	// The names of its contact and type, for the document they belong to.
	let names = $state<{ id: string; contact: string | null; type: string | null } | null>(null);
	let problem = $state<string | null>(null);
	let sheet = $state<HTMLElement | null>(null);
	// What had the focus when it opened, for when it closes.
	let opener: HTMLElement | null = null;
	// The pages, shown as the document view shows them.
	let images = $state<DocumentPages | null>(null);
	// The places of the source, by document, and which source they are of.
	let places = $state<{ key: string; byDocument: Map<string, PlaceOut> } | null>(null);
	const begin = latest();
	const beginPlaces = latest();
	// A source that names all its places at once (an identifier's); the others name them for
	// each document.
	const sourceKey = $derived(
		beam?.source && (beam.source.kind === 'open' || beam.source.kind === 'places')
			? JSON.stringify(beam.source)
			: null
	);
	// What the document shown has to mark, where its source tells it for each document: the place
	// of a value, the open fields of the inbox; the names of the fields. Kept for one document
	// of one source.
	let ownMarks = $state<{
		id: string;
		source: string;
		place: PlaceOut | null;
		checks: Check[];
		hits: TextHit[];
		search?: SearchPlaces;
	} | null>(null);
	let fields = $state<{ id: string; name: string }[] | null>(null);
	const beginOwn = latest();

	async function load(wanted: string) {
		const current = begin();
		problem = null;
		try {
			const found = await unwrap(
				api.GET('/api/v1/documents/{id}', { params: { path: { id: wanted } } })
			);
			if (!current()) return;
			document = found;
			asked = found.id;
			void loadNames(found, current);
		} catch (error) {
			if (!current()) return;
			if (error instanceof ApiError && error.status === 404) {
				toast.info(m.beam_gone());
				closeBeam();
				return;
			}
			problem = describeError(error);
		}
	}

	/** The names of its contact and type, for the head; without them it shows the rest. */
	async function loadNames(shown: Document, current: () => boolean) {
		const [contact, type] = await Promise.allSettled([
			shown.contact_id
				? unwrap(api.GET('/api/v1/contacts/{id}', { params: { path: { id: shown.contact_id } } }))
				: null,
			shown.document_type_id
				? unwrap(
						api.GET('/api/v1/document-types/{id}', {
							params: { path: { id: shown.document_type_id } }
						})
					)
				: null
		]);
		if (!current()) return;
		names = {
			id: shown.id,
			contact: contact.status === 'fulfilled' ? (contact.value?.name ?? null) : null,
			type: type.status === 'fulfilled' ? (type.value?.name ?? null) : null
		};
	}

	$effect(() => {
		const wanted = id;
		untrack(() => {
			if (wanted !== null) {
				if (!wasOpen) names = null;
				asked = wasOpen ? wanted : null;
			}
			wasOpen = wanted !== null;
		});
		if (wanted) void load(wanted);
	});

	/** The places of the Beam's source; without them it shows the pages unmarked. */
	async function loadPlaces(source: ValueSource, key: string) {
		const current = beginPlaces();
		try {
			const found =
				source.kind === 'open'
					? (
							await unwrap(
								api.GET('/api/v1/identifiers/open/{kind}/{ref}', {
									params: { path: { kind: source.identifier, ref: source.ref } }
								})
							)
						).places
					: (
							await unwrap(
								api.GET('/api/v1/identifiers/places/{kind}/{ref}', {
									params: { path: { kind: source.identifier, ref: source.ref } }
								})
							)
						).places;
			if (!current()) return;
			places = { key, byDocument: new Map(found.map((place) => [place.document_id, place])) };
		} catch {
			// The pages show all the same, unmarked.
		}
	}

	$effect(() => {
		const source = beam?.source;
		if (!source || (source.kind !== 'open' && source.kind !== 'places')) return;
		if (!sourceKey || places?.key === sourceKey) return;
		void loadPlaces(source, sourceKey);
	});

	/** What `wanted` has to mark by its source: a value's place, or why it waits in the inbox
	 * (its open fields with the places of their quotes). */
	async function loadOwn(source: BeamSource, wanted: string) {
		const current = beginOwn();
		const from = JSON.stringify(source);
		try {
			if (source.kind === 'fact') {
				const place = await unwrap(
					api.GET('/api/v1/documents/{id}/places/{kind}/{ref}', {
						params: { path: { id: wanted, kind: source.identifier, ref: source.ref } }
					})
				);
				if (current()) ownMarks = { id: wanted, source: from, place, checks: [], hits: [] };
				return;
			}
			if (source.kind === 'search') {
				const search = await unwrap(
					api.POST('/api/v1/documents/{id}/search-places', {
						params: { path: { id: wanted } },
						body: { q: source.words }
					})
				);
				if (current()) {
					ownMarks = { id: wanted, source: from, place: null, checks: [], hits: [], search };
				}
				return;
			}
			if (source.kind === 'rule') {
				const found = await unwrap(
					api.GET('/api/v1/rules/{id}/apply/hits/{document_id}', {
						params: { path: { id: source.rule, document_id: wanted } }
					})
				);
				if (current()) {
					ownMarks = { id: wanted, source: from, place: null, checks: [], hits: found.hits };
				}
				return;
			}
			const found = await unwrap(
				api.GET('/api/v1/documents/{id}/review', { params: { path: { id: wanted } } })
			);
			if (!current()) return;
			const checks = found.open.flatMap((node) => node.fields);
			ownMarks = { id: wanted, source: from, place: null, checks, hits: [] };
			if (fields === null && checks.some((check) => fieldId(check.field) !== null)) {
				void loadFields();
			}
		} catch {
			// The pages show all the same, unmarked.
		}
	}

	/** The names of the fields, for the marks of the inbox; until they are there, and without them,
	 * the mark of one stands without a name. */
	async function loadFields() {
		try {
			fields = await unwrap(api.GET('/api/v1/fields'));
		} catch {
			// The marks stand all the same.
		}
	}

	const ownKey = $derived(beam?.source ? JSON.stringify(beam.source) : null);
	/** The marks of the document shown, as its source of now names them. */
	const own = $derived(
		ownMarks && ownMarks.id === id && ownMarks.source === ownKey ? ownMarks : null
	);

	$effect(() => {
		const source = beam?.source;
		if (!source || source.kind === 'open' || source.kind === 'places') return;
		if (!id || own) return;
		void loadOwn(source, id);
	});

	// Closed: what was marked is over; opened again, the document is asked anew.
	$effect(() => {
		if (!beam) ownMarks = null;
	});

	/** The name of an open field; empty while that of a custom one is not known. */
	function nameOf(field: string): string {
		const custom = fieldId(field);
		if (custom === null) return fieldLabel(field, null);
		return fields?.find((entry) => entry.id === custom)?.name ?? '';
	}

	const place = $derived.by(() => {
		if (!id) return null;
		if (own?.place) return own.place;
		return places && places.key === sourceKey ? (places.byDocument.get(id) ?? null) : null;
	});
	// Each place on each of its pages; the fact's own one with its kind and a halo. From the
	// inbox, each open field's quote with its name, the first with a halo.
	const marks = $derived.by<Mark[]>(() => {
		if (beam?.source?.kind === 'review') {
			if (!own) return [];
			return own.checks.flatMap((check, index) =>
				marksOf(check.field, nameOf(check.field), check, { pinned: index === 0 })
			);
		}
		if (beam?.source?.kind === 'rule') {
			if (!own) return [];
			return own.hits.flatMap((hit, index) =>
				hit.occurrences.flatMap((occurrence, place) =>
					marksAt(occurrence.locations, {
						key: `hit-${index}-${place}`,
						label: place === 0 ? shortened(hit.value, MAX_LABEL) : '',
						pinned: index === 0 && place === 0
					})
				)
			);
		}
		if (beam?.source?.kind === 'search') {
			if (!own?.search) return [];
			return own.search.occurrences.flatMap((occurrence, index) =>
				marksAt(occurrence.locations, { key: `word-${index}`, label: '', pinned: occurrence.own })
			);
		}
		const source = beam?.source;
		if (!place || !source) return [];
		const kind = kindLabel(source.identifier);
		return place.occurrences.flatMap((occurrence, index) =>
			marksAt(occurrence.locations, {
				key: `place-${index}`,
				label: occurrence.own ? kind : '',
				pinned: occurrence.own
			})
		);
	});

	// To the fact's own place (else the first; the first quote) once the pages stand. Page and
	// boxes each on their own: a name that comes later makes the marks anew, not their places.
	const first = $derived.by(() => {
		const occurrence = place?.occurrences.find((item) => item.own) ?? place?.occurrences[0];
		return occurrence?.locations[0] ?? marks.find((mark) => mark.pinned) ?? marks[0];
	});
	const page = $derived(first?.page);
	const boxes = $derived(first?.boxes);
	$effect(() => {
		if (page === undefined || !boxes || !images || document?.id !== asked) return;
		const [shown, target] = [images, { page, boxes }];
		const timer = setTimeout(() => shown.reveal(target), BEAM_REVEAL_WAIT);
		return () => clearTimeout(timer);
	});

	// An entry whose parts are gone (a reload; the edit is gone too) closes.
	$effect(() => {
		if (beam?.parts && !parts) closeBeam();
	});

	// To the page of the part it was opened at, once its pages stand.
	$effect(() => {
		const shown = partPages;
		const first = beam?.page ?? 1;
		if (!part || !shown || first <= 1) return;
		const timer = setTimeout(() => shown.reveal({ page: first, boxes: [] }), BEAM_REVEAL_WAIT);
		return () => clearTimeout(timer);
	});

	const meta = $derived(
		document?.id === asked
			? [
					names?.id === document.id ? names.contact : null,
					names?.id === document.id ? names.type : null,
					document.document_date ? formatDate(document.document_date) : null
				]
					.filter(Boolean)
					.join(' · ')
			: ''
	);

	function keydown(event: KeyboardEvent) {
		if (!beam || event.altKey || event.ctrlKey || event.metaKey) return;
		const target = event.target as HTMLElement | null;
		// The pages' own keys (+ − 0, scrolling) and fields stay theirs.
		if (target?.closest('[role="document"], input, textarea, select')) return;
		if (event.key === 'ArrowLeft') beamTo(beam.index - 1);
		else if (event.key === 'ArrowRight') beamTo(beam.index + 1);
		else return;
		event.preventDefault();
	}

	async function open() {
		if (!beam || !id) return;
		const [href, from] = [documentHref(id, beam.origin), beam.from];
		await leaveBeam();
		await jumpTo(href, from);
	}
</script>

<Sheet.Root
	byEntry
	open={beam !== null}
	onOpenChange={(next) => {
		if (!next) closeBeam();
	}}
>
	<!-- The sheet itself takes the focus: ← → work at once, and no tooltip shows unasked. Above
	     every dialog (z-60, web/DESIGN.md "Beam"), whichever was mounted last; the page behind
	     stays sharp. No shadow: its border and the backdrop set it off. -->
	<Sheet.Content
		bind:ref={sheet}
		data-beam
		side="right"
		overlayClass="z-[60] supports-backdrop-filter:backdrop-blur-none"
		showCloseButton={false}
		tabindex={-1}
		onOpenAutoFocus={(event) => {
			event.preventDefault();
			opener =
				window.document.activeElement instanceof HTMLElement ? window.document.activeElement : null;
			sheet?.focus();
		}}
		onCloseAutoFocus={(event) => {
			// Back to what opened it, without scrolling.
			event.preventDefault();
			if (opener?.isConnected) opener.focus({ preventScroll: true });
			opener = null;
		}}
		onkeydown={keydown}
		class="z-[60] gap-0 p-0 shadow-none outline-none data-[side=right]:w-full data-[side=right]:sm:max-w-[40rem]"
	>
		<div class="flex shrink-0 items-start gap-3 py-3 pr-2 pl-4 sm:pl-5">
			<div class="min-w-0 flex-1">
				<Eyebrow>{m.beam_name()}</Eyebrow>
				<Sheet.Title class="truncate text-base font-semibold">
					{part ? part.title : document?.id === asked ? document.title : '…'}
				</Sheet.Title>
				<Sheet.Description class="truncate text-sm text-muted-foreground">
					{part ? part.meta : meta}
				</Sheet.Description>
			</div>
			<Sheet.Close>
				{#snippet child({ props })}
					<IconButton {...props} label={m.close()} side="bottom">
						<X aria-hidden="true" />
					</IconButton>
				{/snippet}
			</Sheet.Close>
		</div>
		{#if beam && beamCount(beam) > 1}
			{const total = $derived(beamCount(beam))}
			<Stepper
				class="shrink-0 px-4 pb-3 sm:px-5"
				side="start"
				label={parts ? m.beam_parts() : m.beam_documents()}
				text={parts
					? m.beam_part_position({
							current: formatNumber(beam.index + 1),
							total: formatNumber(total)
						})
					: beam.source?.kind === 'open' || beam.source?.kind === 'places'
						? m.beam_place_position({
								current: formatNumber(beam.index + 1),
								total: formatNumber(total)
							})
						: m.beam_position({
								current: formatNumber(beam.index + 1),
								total: formatNumber(total)
							})}
				previous={beam.index > 0 ? () => beamTo(beam!.index - 1) : null}
				next={beam.index < total - 1 ? () => beamTo(beam!.index + 1) : null}
				previousLabel={m.doc_previous()}
				nextLabel={m.doc_next()}
			/>
		{/if}
		<div class="flex min-h-0 flex-1 flex-col border-t bg-surface p-3">
			{#if part}
				{#key beam?.index}
					<PageImages
						bind:this={partPages}
						pages={part.pages}
						label={m.beam_pages({ title: part.title })}
						note={null}
						start="one"
					/>
				{/key}
			{:else if problem}
				<LoadProblem {problem} onretry={() => id && load(id)} />
			{:else if document?.id !== asked}
				<Loading class="py-16 text-center" />
			{:else}
				{#if own?.search?.matched === 0}
					<p class="pb-2 text-sm text-muted-foreground">{m.beam_meaning_only()}</p>
				{/if}
				<DocumentPages
					bind:this={images}
					{document}
					{marks}
					label={m.beam_pages({ title: document.title })}
					start="one"
				/>
			{/if}
		</div>
		{#if !part}
			<div
				class="flex shrink-0 justify-end border-t px-4 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:px-5"
			>
				<Button
					variant="outline"
					class="max-sm:w-full"
					disabled={document?.id !== asked}
					onclick={open}
				>
					{m.beam_open_document()}
					<ArrowRight aria-hidden="true" />
				</Button>
			</div>
		{/if}
	</Sheet.Content>
</Sheet.Root>
