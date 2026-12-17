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

	// The presets of `lektohq/lekto-presets` to choose from: searched by name and description, in
	// one language (the UI's, while there are presets in it), by kind where the dialog offers
	// several; each with what comes along, what an import assigns and whether one of its name is
	// here. The chosen ones (`chosen`, their paths) go on to the preview together.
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

	/** What comes along with the thing a preset is about. */
	function along(entry: PresetEntry): string {
		return formatList(entry.things.slice(1).map(namedThing));
	}

	function toggle(path: string, on: boolean) {
		chosen = on ? [...chosen, path] : chosen.filter((other) => other !== path);
	}
</script>

<div class="flex flex-col gap-3">
	<div class="flex items-center gap-2">
		<SearchField
			bind:value={query}
			class="min-w-0 flex-1"
			label={m.preset_search_label()}
			placeholder={inLanguage.length === 1
				? m.preset_search_one()
				: m.preset_search({ count: formatNumber(inLanguage.length) })}
		/>
		{#if languages.length > 1}
			<Select
				class="w-36 shrink-0"
				aria-label={m.language_label()}
				value={shownLanguage}
				options={languages.map((each) => ({ value: each, label: LANGUAGE_NAMES[each] }))}
				onchange={(value) => (language = value)}
			/>
		{/if}
	</div>
	{#if kindsShown.length > 1}
		<!-- One kind or all, with counts: it narrows the list (web/DESIGN.md, "Tabs and switches"). -->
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
	{/if}
	{#if shown.length === 0}
		<EmptyNote>{query ? m.preset_none_found() : m.preset_none()}</EmptyNote>
	{:else}
		<ul class="flex flex-col gap-2" aria-label={m.preset_list()}>
			{#each shown as entry (entry.path)}
				<Card.Root as="li" size="row">
					<Choice
						class="w-full max-w-full"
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
							{#if entry.things.length > 1}
								<span class="text-meta text-muted-foreground">
									{m.preset_along({ things: along(entry) })}
								</span>
							{/if}
							{#if entry.placeholders.length > 0}
								<span class="text-meta text-muted-foreground">
									{m.preset_assigns({ things: formatList(entry.placeholders.map(namedThing)) })}
								</span>
							{/if}
						</span>
					</Choice>
				</Card.Root>
			{/each}
		</ul>
	{/if}
	<p class="text-meta text-muted-foreground">{m.preset_source_note()}</p>
</div>
