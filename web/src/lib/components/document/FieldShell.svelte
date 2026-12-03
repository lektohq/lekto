<script lang="ts" module>
	/** The reasons that call the name the signals proposed new (`core/domain/verdict.py`). */
	const NEW_NAME_REASONS: ReadonlySet<string> = new Set([
		'contact_new_proposed',
		'sender_not_a_contact',
		'type_new_proposed'
	]);
</script>

<script lang="ts">
	import Lightbulb from '@lucide/svelte/icons/lightbulb';
	import SearchX from '@lucide/svelte/icons/search-x';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import { tick, type Snippet } from 'svelte';
	import { formatNumber } from '#lib/i18n.ts';
	import { chosen, namedAs, resolveNew } from '#lib/candidates.ts';
	import type { Candidate, Known } from '#lib/candidates.ts';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import CandidateList from '#lib/components/document/CandidateList.svelte';
	import SourceChip, { SOURCE_CHIP } from '#lib/components/document/SourceChip.svelte';
	import SourcesInfo from '#lib/components/document/SourcesInfo.svelte';
	import { describeValue, fieldLabel } from '#lib/describe.ts';
	import { byPage, provenance, type FieldEvidence, type Place } from '#lib/document-view.ts';
	import type { FieldDefinition, Lookup } from '#lib/masterdata.svelte.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import { nameKey } from '#lib/name-key.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonsText } from '#lib/reasons.ts';
	import { readAnew } from '#lib/review.ts';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { cn } from '#lib/utils.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';

	// One field of the document with what backs it. A field that waits for a decision is a
	// card with the confidence, reason and quote, and what the signals proposed (a click takes
	// one); one Lekto only suggests without making anyone wait (`advice`, the topic) is a calm
	// card with the reason and the candidates; any other is a label and the input, with the
	// page of its quote and where its value comes from. Hovering or focusing it marks the quote
	// in the viewer.
	let {
		key,
		label,
		inputId,
		evidence,
		lookup,
		review = false,
		advice = false,
		quoted = true,
		applies = true,
		active = false,
		required = false,
		byHand = false,
		hint = null,
		onfocus,
		onjump,
		onpick,
		oncreate,
		known = [],
		current,
		field,
		children
	}: {
		key: string;
		label: string;
		inputId: string;
		evidence?: FieldEvidence;
		lookup: Lookup;
		/** The document is being reviewed: open fields are cards. */
		review?: boolean;
		/** A suggestion that waits for nobody: a calm card with the candidates. */
		advice?: boolean;
		/** Whether a quote could back it; one never quoted (the topic) tells no missing one. */
		quoted?: boolean;
		/** The checked value is still the field's (its quote's places still apply). */
		applies?: boolean;
		active?: boolean;
		/** The field must have a value (a required field of the document's type). */
		required?: boolean;
		/** Set by hand only: never read from the document, so it has no quote. */
		byHand?: boolean;
		/** What belongs in the field (its description), under its name. */
		hint?: string | null;
		onfocus: (key: string | null) => void;
		onjump: (key: string, place: Place) => void;
		/** Take a proposed value for the field. */
		onpick?: (key: string, value: unknown) => void;
		/** Makes what a signal proposed by a name Lekto does not know yet (admins: a contact, a
		 * type); a candidate without a value then offers it. */
		oncreate?: (key: string, name: string) => void;
		/** What the field offers by name (the contacts, the types): a name the signals proposed
		 * as new that is one of them by now is that one. */
		known?: readonly Known[];
		/** What the field holds now: its candidate is marked. */
		current?: unknown;
		/** A field of the document's type: its values as its type shows them (a number). */
		field?: FieldDefinition;
		children: Snippet;
	} = $props();

	const shown = (value: unknown) =>
		field ? fieldText(value, field) : describeValue(value, lookup);

	const check = $derived(evidence?.check);
	// A name the signals proposed as new that is a contact or type by now (made from its offer,
	// or elsewhere since the check): the check still calls it new, the card no more.
	const madeSince = $derived(check?.new_name ? namedAs(known, check.new_name) : undefined);
	const candidates = $derived(resolveNew(check?.candidates ?? [], known));
	const reason = $derived.by(() => {
		if (!check) return null;
		const options = { field: (name: string) => fieldLabel(name, lookup) };
		const stale = (check.reasons ?? []).filter((entry) => NEW_NAME_REASONS.has(entry.code));
		if (!madeSince || stale.length === 0) return reasonsText(check.reasons, check.reason, options);
		const made =
			key === 'contact'
				? m.review_made_contact({ name: madeSince.label })
				: m.review_made_type({ name: madeSince.label });
		const rest = (check.reasons ?? []).filter((entry) => !stale.includes(entry));
		return [made, reasonsText(rest, null, options)].filter(Boolean).join('; ');
	});
	// A new version that reads something else than a person confirmed: the field keeps the
	// confirmed value, the card names the new reading.
	const anew = $derived(check ? readAnew(check) : null);
	const card = $derived(review && evidence?.open === true);
	const calm = $derived(!card && advice && evidence !== undefined);
	const kind = $derived(check ? provenance(check) : null);
	// One chip per page; beyond `CHIPS` pages the rest behind "+N".
	const CHIPS = 6;
	const places = $derived(byPage(applies ? (check?.locations ?? []) : []));
	// "+N" shows all pages of these places; other places (the field read again) start collapsed
	// again (issue #71), the same ones after the document was loaded again stay as they are.
	const placesKey = $derived(places.map((place) => place.page).join(' '));
	let expandedFor = $state<string | null>(null);
	const allPages = $derived(expandedFor === placesKey);
	const shownPlaces = $derived(allPages ? places : places.slice(0, CHIPS));
	const hiddenPlaces = $derived(places.length - shownPlaces.length);
	const labelId = $derived(`${inputId}-label`);
	const hintId = $derived(`${inputId}-hint`);
	const sources = $derived(check && applies ? chosen(check) : []);
	const pick = $derived(onpick ? (value: unknown) => onpick(key, value) : undefined);
	const create = $derived(oncreate ? (name: string) => oncreate(key, name) : undefined);
	// Whether the new name stands among the candidates as the offer to make it (admins): a check
	// from before such candidates carries none, and its line then names it.
	const offered = $derived.by(() => {
		const name = check?.new_name;
		if (!create || !name) return false;
		return candidates.some((item) => item.value === null && nameKey(item.label) === nameKey(name));
	});

	// The mark stays while the field holds the focus: the pointer leaving changes nothing then,
	// and the focus leaving only counts once it is neither in the field nor in a list the field
	// opened (a popover stands outside the field in the page; its trigger says it is open).
	function holdsFocus(shell: HTMLElement): boolean {
		return (
			shell.contains(window.document.activeElement) ||
			shell.querySelector('[aria-expanded="true"]') !== null
		);
	}

	function leave(event: MouseEvent) {
		if (!holdsFocus(event.currentTarget as HTMLElement)) onfocus(null);
	}

	async function blur(event: FocusEvent) {
		const shell = event.currentTarget as HTMLElement;
		if (event.relatedTarget instanceof Node && shell.contains(event.relatedTarget)) return;
		// Where the focus went is settled a moment later (a popover takes it as it opens).
		await tick();
		if (!holdsFocus(shell)) onfocus(null);
	}
</script>

<!-- Before a proposed contact its logo or initials, before a proposed type its icon. -->
{#snippet lead(candidate: Candidate)}
	{#if key === 'contact'}
		{@const found = lookup.contacts.find((entry) => entry.id === candidate.value)}
		{#if found}<ContactAvatar contact={found} size="xs" />{/if}
	{:else if key === 'document_type'}
		{@const found = lookup.documentTypes.find((entry) => entry.id === candidate.value)}
		<TypeIcon icon={found?.icon} class="size-3.5 text-muted-foreground" />
	{/if}
{/snippet}

{#snippet labelText()}
	{label}{#if required}<span class="text-destructive" aria-hidden="true">&nbsp;*</span><span
			class="sr-only"
		>
			({m.field_required()})
		</span>{/if}
{/snippet}

{#snippet chips()}
	{#each shownPlaces as place (place.page)}
		<SourceChip {place} onjump={(picked) => onjump(key, picked)} />
	{/each}
	{#if hiddenPlaces > 0}
		<button
			type="button"
			onclick={() => (expandedFor = placesKey)}
			aria-label={hiddenPlaces === 1
				? m.source_more_one()
				: m.source_more({ count: formatNumber(hiddenPlaces) })}
			class={SOURCE_CHIP}
		>
			+{hiddenPlaces}
		</button>
	{/if}
{/snippet}

<div
	role="group"
	aria-labelledby={labelId}
	aria-describedby={hint ? hintId : undefined}
	data-field={key}
	onmouseenter={() => onfocus(key)}
	onmouseleave={leave}
	onfocusin={() => onfocus(key)}
	onfocusout={blur}
	class={cn(
		card
			? cn(
					cardVariants({ size: 'sm', tone: 'open' }),
					'my-1 flex flex-col gap-2.5 transition-shadow'
				)
			: calm
				? cn(cardVariants({ size: 'sm' }), 'my-1 flex flex-col gap-2.5 transition-shadow')
				: '-mx-2.5 flex flex-col gap-1.5 rounded-xl px-2.5 py-2 transition-colors',
		active && (card || calm ? 'ring-2 ring-primary' : 'bg-panel')
	)}
>
	{#if calm && check}
		<div class="flex items-center gap-2">
			<Lightbulb class="size-4 shrink-0 text-brand" aria-hidden="true" strokeWidth={2.2} />
			<label id={labelId} for={inputId} class="font-semibold">{@render labelText()}</label>
		</div>
		{#if reason}<p class="text-sm">{reason}</p>{/if}
		{#if candidates.length}
			<CandidateList {candidates} {current} onpick={pick} {lead} />
		{/if}
	{:else if card && check}
		<div class="flex items-center gap-2">
			<TriangleAlert
				class="size-4 shrink-0 text-lane-yellow-foreground"
				aria-hidden="true"
				strokeWidth={2.2}
			/>
			<label id={labelId} for={inputId} class="font-semibold">{@render labelText()}</label>
		</div>
		{#if reason}<p class="text-sm">{reason}</p>{/if}
		{#if anew !== null}
			<p class="text-sm">
				<span class="text-muted-foreground">{m.review_read_anew()}:</span>
				{shown(anew)}
			</p>
		{/if}
		{#if candidates.length}
			<CandidateList {candidates} {current} onpick={pick} oncreate={create} {lead} />
		{/if}
		{#if check.new_name && (offered || madeSince)}
			<!-- A new name stands among the candidates as well: where it is made there, its offer
			     "„…“ anlegen …" says it already; one that exists by now is taken there. -->
		{:else if check.new_name}
			<p class="text-sm">
				<span class="text-muted-foreground">{m.review_new_name()}:</span>
				{check.new_name}
			</p>
		{:else if (check.suggestion ?? null) === null && (check.proposed ?? null) !== null}
			<p class="text-sm">
				<span class="text-muted-foreground">{m.review_proposed()}:</span>
				{shown(check.proposed)}
			</p>
		{/if}
		{#if byHand}
			<p class="text-sm text-muted-foreground">{m.review_by_hand()}</p>
		{:else if !quoted}
			<!-- Never quoted (the topic): no missing quote to tell. -->
		{:else if kind === 'none'}
			<p
				class="flex items-center gap-2 rounded-lg bg-muted px-2.5 py-2 text-sm text-muted-foreground"
			>
				<SearchX class="size-4 shrink-0" aria-hidden="true" />
				{m.source_none()}
			</p>
		{:else}
			<!-- The quote on its own line, its pages below: many pages never squeeze it. -->
			<div
				class={cn(
					'flex flex-col gap-1.5 rounded-lg px-2.5 py-2 text-sm',
					kind === 'derived' ? 'border border-dashed border-input' : 'bg-muted'
				)}
			>
				<span class="flex items-baseline gap-2">
					<span class="shrink-0 text-muted-foreground">
						{kind === 'derived' ? m.source_derived() : m.review_evidence()}
					</span>
					<q class="min-w-0 flex-1 break-words italic">{check.evidence}</q>
				</span>
				{#if places.length > 0}
					<span class="flex flex-wrap gap-1">{@render chips()}</span>
				{/if}
			</div>
		{/if}
	{:else}
		<div class="flex items-center gap-2">
			<label id={labelId} for={inputId} class="text-sm font-medium text-muted-foreground">
				{@render labelText()}
			</label>
			<span class="ml-auto flex flex-wrap items-center justify-end gap-1">
				{#if sources.length > 0}
					<SourcesInfo candidates={sources} id="{inputId}-sources" />
				{/if}
				{#if places.length > 0}
					{@render chips()}
				{:else if kind === 'none' && quoted}
					<span class="text-xs text-muted-foreground">{m.source_without()}</span>
				{/if}
			</span>
		</div>
	{/if}
	{#if hint}<p id={hintId} class="-mt-0.5 text-xs text-muted-foreground">{hint}</p>{/if}
	{@render children()}
</div>
