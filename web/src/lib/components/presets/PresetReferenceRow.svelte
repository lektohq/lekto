<script lang="ts">
	import PresetTargetPicker from '#lib/components/presets/PresetTargetPicker.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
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
		type PresetTarget,
		targetMissing
	} from '#lib/presets.ts';

	// What things of a preset name that it does not hold, a row of "Zuerst zuordnen": the one
	// here of its name, one here assigned to it, or (not a placeholder) one the import makes of
	// it. A contact, space, user, mailbox or intake folder is a placeholder: only ever assigned.
	// Without a target what names it is not taken: the row says it is open, and the things that
	// wait for it say so in theirs. "Zuordnen" chosen where one of its name is here, or could be
	// made, misses its target until one is picked, and the import waits for it.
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
	const users = $derived(formatList(namedBy(preview, reference)));
	// One made and then left out after all is open again: what names it still needs one.
	const target = $derived<PresetTarget | null>(
		decision?.target === 'skip' ? null : (decision?.target ?? reference.target)
	);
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
		ondecide(decided(decisions, reference, { target: value as PresetTarget, id: null }));
	}
</script>

<li class="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
	<span class="flex min-w-0 flex-1 basis-56 flex-col gap-0.5">
		<span class="flex flex-wrap items-center gap-x-2 gap-y-1">
			<span class="text-sm font-medium" id="{uid}-name">{named}</span>
			{#if targetMissing(decision)}
				<Badge variant="yellow">{m.preset_state_target_missing()}</Badge>
			{:else if target === null}
				<Badge variant="yellow">{m.preset_state_open()}</Badge>
			{:else if target === 'map'}
				<Badge variant="note">{m.preset_state_mapped()}</Badge>
			{/if}
		</span>
		{#if users}
			<span class="text-xs text-muted-foreground">{m.preset_named_by({ names: users })}</span>
		{/if}
	</span>
	<span class="flex w-full flex-col gap-2 sm:w-auto sm:items-end">
		{#if targets.length > 1}
			<Segmented
				size="sm"
				labelledby="{uid}-name"
				value={target ?? ''}
				options={targets}
				onchange={choose}
			/>
		{/if}
		{#if target === 'map' || targets.length === 1}
			<span class="w-full sm:w-64">
				<PresetTargetPicker
					kind={reference.kind}
					{lookup}
					value={decision?.id ?? ''}
					label={m.preset_map_label({ thing: named })}
					onchange={(id) => ondecide(decided(decisions, reference, { target: 'map', id }))}
				/>
			</span>
		{/if}
	</span>
</li>
