<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import PresetTargetPicker from '#lib/components/presets/PresetTargetPicker.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { formatList, quoted } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		comesWith,
		decided,
		type Decisions,
		KIND_NAMES,
		type PresetDecision,
		type PresetLookup,
		type PresetPreview,
		type PresetTarget,
		type PresetThing,
		settingLabel,
		settingValue
	} from '#lib/presets.ts';
	import { reasonText } from '#lib/reasons.ts';

	// One thing of a preset in the preview: what it is, whether one of its name is here and how
	// it differs, what the import does with it (its target) and what of it is left out, with
	// why. A thing here stays as it is unless "Überschreiben" is chosen; a thing assigned is only
	// named. A webhook made from the preset takes its URL and the values of its headers here; a
	// rule is saved active unless its switch is off. An overwrite takes each setting that differs
	// unless its tick is taken off. `onedit` opens the editor of a thing the import makes, filled
	// in from the preset.
	let {
		thing,
		origin = thing,
		preview,
		decisions,
		lookup,
		ondecide,
		onedit
	}: {
		thing: PresetThing;
		/** The thing as the first preview showed it, before any of its settings were changed: what
		 * differs, and the preset's settings. */
		origin?: PresetThing;
		preview: PresetPreview;
		decisions: Decisions;
		lookup: PresetLookup;
		ondecide: (decision: PresetDecision) => void;
		/** Edit the settings it is made with; none where the kind has no such editor here. */
		onedit?: () => void;
	} = $props();

	const uid = $props.id();
	const decision = $derived(decisions.of(thing.kind, thing.name));
	// "Zuordnen" chosen before a target is: the picker shows, nothing is decided yet.
	let mapping = $state(false);
	const target = $derived<PresetTarget>(mapping ? 'map' : thing.target);
	// Refused for a reason that a choice here does not change (rights, an unreadable thing).
	const fixed = $derived(
		thing.refused !== null &&
			thing.refused.code !== 'preset_unassigned' &&
			thing.refused.code !== 'preset_webhook_url_missing'
	);
	const here = $derived(thing.existing_id !== null);
	const targets = $derived([
		here
			? { value: 'existing', label: m.preset_target_existing() }
			: { value: 'create', label: m.preset_target_create() },
		// A rule is no thing to stand for another.
		...(thing.kind === 'rule' ? [] : [{ value: 'map', label: m.preset_target_map() }]),
		{ value: 'skip', label: m.preset_target_skip() }
	]);
	const changing = $derived(target === 'existing' && thing.overwrite);
	const along = $derived(comesWith(preview, thing));
	const headers = $derived(
		thing.kind === 'webhook' && Array.isArray(thing.settings.headers)
			? (thing.settings.headers as string[])
			: []
	);
	const bodyTemplate = $derived(
		typeof thing.settings.body_template === 'string' ? thing.settings.body_template : null
	);
	// What the import makes or changes of a rule: active unless switched off.
	const acting = $derived(target === 'create' || changing);

	function decide(change: Partial<PresetDecision>) {
		ondecide(decided(decisions, thing, change));
	}

	function choose(value: string) {
		mapping = value === 'map';
		if (value === 'map') return;
		decide({ target: value as PresetTarget, id: null, overwrite: false, settings: null });
	}

	// What differs from the one here, as first seen; an overwrite takes the ticked ones.
	const differences = $derived(origin.differences);
	const differs = $derived(target === 'existing' && origin.status === 'different');
	const ticked = (setting: string) =>
		decision?.settings === null || decision?.settings === undefined || setting in decision.settings;

	function tick(setting: string, on: boolean) {
		const left = differences.filter((each) => (each === setting ? !on : !ticked(each)));
		decide({
			target: 'existing',
			overwrite: true,
			settings:
				left.length === 0
					? null
					: Object.fromEntries(
							Object.entries(origin.settings).filter(([key]) => !left.includes(key))
						)
		});
	}

	/** The badge of where the thing stands. */
	const badge = $derived.by(
		(): { label: string; tone: 'yellow' | 'note' | 'muted' | 'primary' } => {
			if (thing.refused) return { label: m.preset_state_refused(), tone: 'yellow' };
			if (target === 'map') return { label: m.preset_state_mapped(), tone: 'primary' };
			if (target === 'skip') return { label: m.preset_state_skipped(), tone: 'muted' };
			if (target === 'create') return { label: m.preset_state_new(), tone: 'note' };
			if (thing.status === 'different')
				return {
					label: changing ? m.preset_state_overwritten() : m.preset_state_different(),
					tone: 'note'
				};
			return { label: m.preset_state_same(), tone: 'muted' };
		}
	);
</script>

<Card.Root as="li" size="sm" class="flex flex-col gap-3">
	<div class="flex flex-wrap items-center gap-x-2 gap-y-1">
		<span class="text-meta text-muted-foreground">{KIND_NAMES[thing.kind]()}</span>
		<span class="font-medium">{thing.name}</span>
		<Badge variant={badge.tone}>{badge.label}</Badge>
		{#if along}<span class="text-meta text-muted-foreground">{along}</span>{/if}
		{#if onedit && target === 'create' && !thing.refused}
			<Button type="button" variant="secondary" size="sm" class="ml-auto" onclick={onedit}>
				<Pencil aria-hidden="true" />
				{m.preset_edit()}
			</Button>
		{/if}
	</div>

	{#if thing.refused}
		<p class="text-sm text-lane-yellow-foreground">{reasonText(thing.refused)}</p>
	{/if}

	{#if !fixed}
		<div class="flex flex-wrap items-center gap-2">
			<span class="text-meta text-muted-foreground" id="{uid}-target">{m.preset_target()}</span>
			<Segmented
				size="sm"
				labelledby="{uid}-target"
				value={target}
				options={targets}
				onchange={choose}
			/>
		</div>

		{#if target === 'map'}
			<div class="flex flex-col gap-1">
				<PresetTargetPicker
					kind={thing.kind}
					{lookup}
					value={decision?.id ?? ''}
					label={m.preset_map_label({ thing: `${KIND_NAMES[thing.kind]()} ${quoted(thing.name)}` })}
					onchange={(id) => decide({ target: 'map', id, overwrite: false })}
				/>
				<p class="text-meta text-muted-foreground">{m.preset_map_hint()}</p>
			</div>
		{/if}

		{#if differs}
			<Segmented
				size="sm"
				label={m.preset_overwrite_label()}
				value={decision?.overwrite ? 'overwrite' : 'keep'}
				options={[
					{ value: 'keep', label: m.preset_keep() },
					{ value: 'overwrite', label: m.preset_overwrite() }
				]}
				onchange={(value) =>
					decide({ target: 'existing', overwrite: value === 'overwrite', settings: null })}
			/>
			{#if origin.here}
				<div
					class="grid grid-cols-[minmax(0,10rem)_minmax(0,1fr)_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm"
					role="table"
					aria-label={m.preset_differences()}
				>
					<div role="row" class="contents text-meta text-muted-foreground">
						<span role="columnheader">{m.preset_setting()}</span>
						<span role="columnheader">{m.preset_here()}</span>
						<span role="columnheader">{m.preset_file()}</span>
					</div>
					{#each differences as setting (setting)}
						<div role="row" class="contents">
							<span role="rowheader" class="text-muted-foreground">
								{#if decision?.overwrite}
									<!-- Each setting that differs is overwritten unless taken off. -->
									<Choice
										checked={ticked(setting)}
										aria-label={m.preset_overwrite_setting({ setting: settingLabel(setting) })}
										onchange={(event) => tick(setting, event.currentTarget.checked)}
									>
										{settingLabel(setting)}
									</Choice>
								{:else}
									{settingLabel(setting)}
								{/if}
							</span>
							<span role="cell" class="break-words">{settingValue(origin.here[setting])}</span>
							<span role="cell" class="break-words">{settingValue(origin.settings[setting])}</span>
						</div>
					{/each}
				</div>
			{:else}
				<p class="text-sm">
					{m.preset_differs_in({ settings: formatList(differences.map(settingLabel)) })}
				</p>
			{/if}
			{#if changing}
				{#if thing.differences.includes('retention')}
					<p class="text-meta text-muted-foreground">{m.preset_retention_recount()}</p>
				{/if}
				{#if thing.differences.includes('title_pattern')}
					<p class="text-meta text-muted-foreground">{m.preset_title_pattern_rule()}</p>
				{/if}
				{#if thing.kind === 'field' && thing.differences.includes('template')}
					<p class="text-meta text-muted-foreground">{m.preset_template_recount()}</p>
				{/if}
			{:else}
				<p class="text-meta text-muted-foreground">{m.preset_keep_hint()}</p>
			{/if}
		{/if}

		{#if thing.kind === 'webhook' && target === 'create'}
			<div class="flex flex-col gap-3">
				<Field.Field>
					<Field.Label for="{uid}-url">{m.webhook_url()}</Field.Label>
					<Input
						id="{uid}-url"
						type="url"
						inputmode="url"
						autocomplete="off"
						value={decision?.url ?? ''}
						oninput={(event) =>
							decide({ target: 'create', url: event.currentTarget.value || null })}
					/>
				</Field.Field>
				{#each headers as header (header)}
					<Field.Field>
						<Field.Label for="{uid}-header-{header}">
							{m.preset_webhook_header({ name: header })}
						</Field.Label>
						<Input
							id="{uid}-header-{header}"
							type="password"
							autocomplete="off"
							value={decision?.headers?.[header] ?? ''}
							oninput={(event) =>
								decide({
									target: 'create',
									headers: { ...decision?.headers, [header]: event.currentTarget.value }
								})}
						/>
					</Field.Field>
				{/each}
				{#if bodyTemplate}
					<div class="flex flex-col gap-1">
						<span class="text-meta text-muted-foreground" aria-hidden="true">
							{m.preset_webhook_body()}
						</span>
						<!-- It scrolls: a region the keyboard reaches. -->
						<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
						<pre
							role="region"
							tabindex="0"
							aria-label={m.preset_webhook_body()}
							class="max-h-40 overflow-auto rounded-xl border bg-surface px-3 py-2 font-mono text-meta whitespace-pre-wrap">{bodyTemplate}</pre>
					</div>
				{/if}
				<p class="text-meta text-muted-foreground">{m.preset_webhook_note()}</p>
			</div>
		{/if}

		{#if thing.kind === 'rule' && acting}
			<SwitchRow
				label={m.preset_rule_active()}
				line={m.preset_rule_active_line()}
				bind:checked={() => decision?.enabled ?? true, (enabled) => decide({ enabled })}
			/>
		{/if}
	{/if}

	{#if thing.skipped.length > 0}
		<ul class="flex flex-col gap-1 text-meta" aria-label={m.preset_skipped()}>
			{#each thing.skipped as skipped (skipped.setting)}
				<li class="flex flex-wrap gap-x-2">
					<Badge variant="muted">{m.preset_state_refused()}</Badge>
					<span class="font-mono">{skipped.setting}</span>
					<span class="text-muted-foreground">{reasonText(skipped.reason)}</span>
				</li>
			{/each}
		</ul>
	{/if}
</Card.Root>
