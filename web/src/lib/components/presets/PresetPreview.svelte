<script lang="ts">
	import PresetReferenceCard from '#lib/components/presets/PresetReferenceCard.svelte';
	import PresetThingCard from '#lib/components/presets/PresetThingCard.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		counts,
		countsText,
		type Decisions,
		KIND_TITLES,
		keyOf,
		type PresetDecision,
		type PresetKind,
		type PresetLookup,
		type PresetPreview,
		type PresetThing,
		THING_KINDS
	} from '#lib/presets.ts';
	import { reasonText } from '#lib/reasons.ts';

	// What an import would do, before anything is saved: how many things it makes, changes,
	// assigns, keeps and leaves out; what of the preset Lekto does not read (`notes`); each
	// thing by kind, in the order types, groups, fields, tags, webhooks, rules, lenses; then
	// what they name that the preset does not hold, to assign. Every choice goes to `ondecide`;
	// the dialog asks for the preview again with it.
	let {
		preview,
		decisions,
		lookup,
		origins = new Map(),
		ondecide,
		onedit,
		editable = []
	}: {
		preview: PresetPreview;
		/** Each thing as the first preview showed it (`keyOf`), before its settings changed. */
		origins?: ReadonlyMap<string, PresetThing>;
		decisions: Decisions;
		lookup: PresetLookup;
		ondecide: (decision: PresetDecision) => void;
		/** Edit a thing the import makes; `editable` says of which kinds. */
		onedit?: (thing: PresetThing) => void;
		editable?: readonly PresetKind[];
	} = $props();

	const sections = $derived(
		THING_KINDS.map((kind) => ({
			kind,
			things: preview.things.filter((thing) => thing.kind === kind)
		})).filter((section) => section.things.length > 0)
	);
	const parts = $derived(countsText(counts(preview)));
</script>

<div class="flex flex-col gap-5">
	<div class="flex flex-col gap-2">
		<p class="text-sm text-muted-foreground">{m.preset_preview_intro()}</p>
		{#if parts.length > 0}
			<div class="flex flex-wrap gap-1.5" aria-label={m.preset_counts()}>
				{#each parts as part (part)}<Badge variant="muted">{part}</Badge>{/each}
			</div>
		{/if}
	</div>

	{#if preview.notes.length > 0}
		<Alert.Root variant="warning">
			<Alert.Title>{m.preset_notes()}</Alert.Title>
			<Alert.Description>
				<ul class="flex flex-col gap-1">
					{#each preview.notes as note, index (index)}
						<li>
							{reasonText(note.reason)}{#if note.file}<span class="font-mono">
									· {note.file}
								</span>{/if}
						</li>
					{/each}
				</ul>
			</Alert.Description>
		</Alert.Root>
	{/if}

	{#each sections as section (section.kind)}
		<section class="flex flex-col gap-2">
			<SectionTitle level={3} size="card">{KIND_TITLES[section.kind]?.()}</SectionTitle>
			<ul class="flex flex-col gap-2">
				{#each section.things as thing (keyOf(thing.kind, thing.name))}
					<PresetThingCard
						{thing}
						origin={origins.get(keyOf(thing.kind, thing.name))}
						{preview}
						{decisions}
						{lookup}
						{ondecide}
						onedit={onedit && editable.includes(thing.kind) ? () => onedit(thing) : undefined}
					/>
				{/each}
			</ul>
		</section>
	{/each}

	{#if preview.references.length > 0}
		<section class="flex flex-col gap-2">
			<SectionTitle
				level={3}
				size="card"
				tip={{ name: m.preset_references(), text: m.preset_references_hint() }}
			>
				{m.preset_references()}
			</SectionTitle>
			<ul class="flex flex-col gap-2">
				{#each preview.references as reference (keyOf(reference.kind, reference.name))}
					<PresetReferenceCard {reference} {preview} {decisions} {lookup} {ondecide} />
				{/each}
			</ul>
		</section>
	{/if}
</div>
