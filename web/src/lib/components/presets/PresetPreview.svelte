<script lang="ts">
	import PresetReferenceRow from '#lib/components/presets/PresetReferenceRow.svelte';
	import PresetThingRow from '#lib/components/presets/PresetThingRow.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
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

	// What an import would do, before anything is saved (web/DESIGN.md, "Presets"): what of the
	// preset Lekto does not read (`notes`); first what the things name that the preset does not
	// hold, to assign; then each kind as a card of rows, in the order types, groups, fields,
	// tags, webhooks, rules, lenses. How many it makes and changes the dialog's foot says. Every
	// choice goes to `ondecide`; the dialog asks for the preview again with it.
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
</script>

<div class="flex flex-col gap-6">
	{#if preview.notes.length > 0}
		<Alert.Root variant="warning">
			<Alert.Title>{m.preset_notes()}</Alert.Title>
			<Alert.Description>
				<ul class="flex flex-col gap-1">
					{#each preview.notes as note, index (index)}
						<li>
							{reasonText(note.reason)}
							{#if note.file}
								<span class="text-muted-foreground">{m.preset_in_file({ file: note.file })}</span>
							{/if}
						</li>
					{/each}
				</ul>
			</Alert.Description>
		</Alert.Root>
	{/if}

	{#if preview.references.length > 0}
		<section class="flex flex-col gap-3">
			<SectionTitle
				level={3}
				size="card"
				tip={{ name: m.preset_references(), text: m.preset_references_hint() }}
			>
				{m.preset_references()}
			</SectionTitle>
			<Card.Root as="ul" size="flush" class="flex flex-col divide-y overflow-hidden">
				{#each preview.references as reference (keyOf(reference.kind, reference.name))}
					<PresetReferenceRow {reference} {preview} {decisions} {lookup} {ondecide} />
				{/each}
			</Card.Root>
		</section>
	{/if}

	{#each sections as section (section.kind)}
		<section class="flex flex-col gap-3">
			<SectionTitle level={3} size="card">{KIND_TITLES[section.kind]?.()}</SectionTitle>
			<Card.Root as="ul" size="flush" class="flex flex-col divide-y overflow-hidden">
				{#each section.things as thing (keyOf(thing.kind, thing.name))}
					<PresetThingRow
						{thing}
						origin={origins.get(keyOf(thing.kind, thing.name))}
						{preview}
						{decisions}
						{lookup}
						{ondecide}
						onedit={onedit && editable.includes(thing.kind) ? () => onedit(thing) : undefined}
					/>
				{/each}
			</Card.Root>
		</section>
	{/each}
</div>
