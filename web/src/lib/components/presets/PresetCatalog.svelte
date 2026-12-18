<script lang="ts">
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import { formatList, formatNumber, getLocale, LANGUAGE_NAMES, type Locale } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		KIND_NAMES,
		KIND_TITLES,
		THING_KINDS,
		namedThing,
		type PresetEntry,
		type PresetKind
	} from '#lib/presets.ts';
	import { cn } from '#lib/utils.ts';

	// The presets of `lektohq/lekto-presets` to choose from (web/DESIGN.md, "Presets"): searched by
	// name and description, in one language (the UI's, while there are presets in it), by kind
	// where the dialog offers several; rows of one card, each with what it brings along (one of a
	// kind by name, more by count), what an import assigns and whether one of its name is here.
	// The chosen ones (`chosen`, their paths) go on to the preview together.
	let {
		entries,
		kinds = null,
		chosen = $bindable([])
	}: {
		entries: readonly PresetEntry[];
		/** The kinds the dialog offers; null: all. */
		kinds?: readonly PresetKind[] | null;
		chosen?: string[];
	} = $props();

	const offered = $derived(entries.filter((entry) => !kinds || kinds.includes(entry.kind)));
	const languages = $derived(
		[...new Set(offered.map((entry) => entry.language))].filter(
			(language): language is Locale => language !== null && language in LANGUAGE_NAMES
		)
	);
	let query = $state('');
	let language = $state<string>(getLocale());
	let kind = $state<PresetKind | null>(null);
	// The UI's language while there are presets in it, else the first there is.
	const shownLanguage = $derived(
		languages.includes(language as Locale) ? language : (languages[0] ?? '')
	);
	const inLanguage = $derived(
		offered.filter((entry) => !shownLanguage || entry.language === shownLanguage)
	);
	const kindsShown = $derived(
		THING_KINDS.filter((each) => inLanguage.some((entry) => entry.kind === each))
	);
	const shown = $derived(
		inLanguage.filter(
			(entry) => (kind === null || entry.kind === kind) && matches(entry, query.trim())
		)
	);

	function matches(entry: PresetEntry, words: string): boolean {
		if (!words) return true;
		const text = `${entry.name} ${entry.description ?? ''}`.toLocaleLowerCase();
		return words
			.toLocaleLowerCase()
			.split(/\s+/)
			.every((word) => text.includes(word));
	}

	/** What a preset brings along with the thing it is about: one of a kind by name, more by
	 * count ("Typgruppe „Finanzen“, 3 Felder"); then what an import assigns. */
	function along(entry: PresetEntry): string {
		const rest = entry.things.slice(1);
		const parts = THING_KINDS.flatMap((each) => {
			const of = rest.filter((thing) => thing.kind === each);
			if (of.length === 0) return [];
			if (of.length === 1) return [namedThing(of[0])];
			return [
				m.preset_count_things({
					count: formatNumber(of.length),
					kinds: KIND_TITLES[each]?.() ?? KIND_NAMES[each]()
				})
			];
		});
		return [
			...(parts.length > 0 ? [m.preset_along({ things: formatList(parts) })] : []),
			...(entry.placeholders.length > 0
				? [m.preset_assigns({ things: formatList(entry.placeholders.map(namedThing)) })]
				: [])
		].join(' · ');
	}

	function toggle(path: string, on: boolean) {
		chosen = on ? [...chosen, path] : chosen.filter((other) => other !== path);
	}
</script>

<div class="flex flex-col gap-3">
	<!-- On a phone the search takes the row, language and kinds share the next. -->
	<div class="flex flex-wrap items-center gap-2">
		<SearchField
			bind:value={query}
			class="min-w-0 basis-full sm:flex-1 sm:basis-0"
			label={m.preset_search_label()}
			placeholder={inLanguage.length === 1
				? m.preset_search_one()
				: m.preset_search({ count: formatNumber(inLanguage.length) })}
		/>
		{#if languages.length > 1}
			<Select
				class="w-32 shrink-0 sm:w-36"
				aria-label={m.language_label()}
				value={shownLanguage}
				options={languages.map((each) => ({ value: each, label: LANGUAGE_NAMES[each] }))}
				onchange={(value) => (language = value)}
			/>
		{/if}
		{#if kindsShown.length > 1}
			<!-- One kind or all, with counts: it narrows the list (web/DESIGN.md, "Tabs and switches"). -->
			<div class="min-w-0 flex-1 sm:basis-full">
				<Segmented
					size="sm"
					label={m.preset_kinds()}
					value={kind ?? ''}
					options={[
						{ value: '', label: m.tag_kinds_all(), count: inLanguage.length },
						...kindsShown.map((each) => ({
							value: each,
							label: KIND_TITLES[each]?.() ?? KIND_NAMES[each](),
							count: inLanguage.filter((entry) => entry.kind === each).length
						}))
					]}
					onchange={(value) => (kind = value === '' ? null : (value as PresetKind))}
				/>
			</div>
		{/if}
	</div>
	{#if shown.length === 0}
		<EmptyNote>{query ? m.preset_none_found() : m.preset_none()}</EmptyNote>
	{:else}
		<!-- Rows of one card; a chosen one is tinted (web/DESIGN.md, "Choosing many"). -->
		<Card.Root
			as="ul"
			size="flush"
			class="flex flex-col divide-y overflow-hidden"
			aria-label={m.preset_list()}
		>
			{#each shown as entry (entry.path)}
				{@const more = along(entry)}
				<li class={cn('transition-colors', chosen.includes(entry.path) && 'bg-panel')}>
					<Choice
						class="w-full max-w-full gap-3 px-4 py-3"
						checked={chosen.includes(entry.path)}
						onchange={(event) => toggle(entry.path, event.currentTarget.checked)}
					>
						<span class="flex min-w-0 flex-1 flex-col gap-1">
							<span class="flex flex-wrap items-center gap-2">
								<span class="font-medium">{entry.name}</span>
								<Badge variant="note">{KIND_NAMES[entry.kind]()}</Badge>
								{#if entry.exists}
									<Badge variant="muted">{m.preset_exists()}</Badge>
								{/if}
							</span>
							{#if entry.description}
								<span class="text-muted-foreground">{entry.description}</span>
							{/if}
							{#if more}
								<span class="text-meta text-muted-foreground">{more}</span>
							{/if}
						</span>
					</Choice>
				</li>
			{/each}
		</Card.Root>
	{/if}
	<p class="text-meta text-muted-foreground">{m.preset_source_note()}</p>
</div>
