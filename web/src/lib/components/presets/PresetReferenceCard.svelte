<script lang="ts">
	import PresetTargetPicker from '#lib/components/presets/PresetTargetPicker.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { formatList, quoted } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		decided,
		type Decisions,
		KIND_NAMES,
		namedBy,
		type PresetDecision,
		type PresetLookup,
		type PresetPreview,
		type PresetReference,
		type PresetTarget
	} from '#lib/presets.ts';

	// What things of a preset name that it does not hold: the one here of its name, one here
	// assigned to it, or (not a placeholder) one the import makes of it. A contact, space, user,
	// mailbox or intake folder is a placeholder: only ever assigned. Without a target what names
	// it is not taken.
	let {
		reference,
		preview,
		decisions,
		lookup,
		ondecide
	}: {
		reference: PresetReference;
		preview: PresetPreview;
		decisions: Decisions;
		lookup: PresetLookup;
		ondecide: (decision: PresetDecision) => void;
	} = $props();

	const uid = $props.id();
	const decision = $derived(decisions.of(reference.kind, reference.name));
	const named = $derived(`${KIND_NAMES[reference.kind]()} ${quoted(reference.name)}`);
	const users = $derived(formatList(namedBy(preview, reference).map(quoted)));
	let mapping = $state(false);
	const target = $derived<PresetTarget | null>(mapping ? 'map' : reference.target);
	const targets = $derived(
		[
			reference.existing_id !== null
				? { value: 'existing', label: m.preset_target_existing() }
				: reference.placeholder
					? null
					: { value: 'create', label: m.preset_target_create() },
			{ value: 'map', label: m.preset_target_map() }
		].filter((option) => option !== null)
	);

	function choose(value: string) {
		mapping = value === 'map';
		if (value !== 'map')
			ondecide(decided(decisions, reference, { target: value as PresetTarget, id: null }));
	}
</script>

<Card.Root as="li" size="sm" class="flex flex-col gap-3">
	<div class="flex flex-wrap items-center gap-x-2 gap-y-1">
		<span class="text-meta text-muted-foreground">{KIND_NAMES[reference.kind]()}</span>
		<span class="font-medium">{reference.name}</span>
		{#if reference.placeholder}
			<Badge variant="note">{m.preset_placeholder()}</Badge>
		{/if}
		{#if users}
			<span class="text-meta text-muted-foreground">{m.preset_named_by({ names: users })}</span>
		{/if}
	</div>
	{#if targets.length > 1}
		<div class="flex flex-wrap items-center gap-2">
			<span class="text-meta text-muted-foreground" id="{uid}-target">{m.preset_target()}</span>
			<Segmented
				size="sm"
				labelledby="{uid}-target"
				value={target ?? ''}
				options={targets}
				onchange={choose}
			/>
		</div>
	{/if}
	{#if target === 'map' || targets.length === 1}
		<PresetTargetPicker
			kind={reference.kind}
			{lookup}
			value={decision?.id ?? reference.id ?? ''}
			label={m.preset_map_label({ thing: named })}
			onchange={(id) => ondecide(decided(decisions, reference, { target: 'map', id }))}
		/>
	{/if}
	{#if target === null}
		<p class="text-meta text-lane-yellow-foreground">
			{m.preset_unassigned_hint({ names: users })}
		</p>
	{:else if target === 'map' || target === 'existing'}
		<p class="text-meta text-muted-foreground">{m.preset_map_hint()}</p>
	{/if}
</Card.Root>
