<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Pencil from '@lucide/svelte/icons/pencil';
	import { untrack } from 'svelte';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import PresetTargetPicker from '#lib/components/presets/PresetTargetPicker.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { namedFields } from '#lib/preset-names.ts';
	import { settingLabel, settingValue } from '#lib/preset-settings.ts';
	import {
		decided,
		type Decisions,
		KIND_NAMES,
		namedBy,
		optionsOf,
		type PresetDecision,
		type PresetLookup,
		type PresetPreview,
		type PresetTarget,
		type PresetThing,
		targetMissing
	} from '#lib/presets.ts';
	import { reasonText } from '#lib/reasons.ts';
	import { session } from '#lib/session.svelte.ts';

	// One thing of a preset in the preview, a row of its kind's card (web/DESIGN.md, "Presets"):
	// its name, where it stands and a line of what the import does with it. The row opens for
	// the rest: its target, keeping or overwriting the one here (each setting that differs is
	// taken unless its tick is taken off), the full editor of one it makes (`onedit`), a
	// webhook's URL and header values, what of it is left out. Open at first only where it needs
	// a hand: a webhook without its URL. A rule's switch stands at the row's end, held while the
	// rule waits for what it names.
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
	let open = $state(untrack(() => thing.refused?.code === 'preset_webhook_url_missing'));
	const decision = $derived(decisions.of(thing.kind, thing.name));
	const target = $derived<PresetTarget>(decision?.target ?? thing.target);
	// Refused for good: no choice here makes it readable. What the person may not make can still be
	// assigned or left out, what they may not overwrite be kept.
	const fixed = $derived(thing.refused?.code === 'preset_unreadable');
	// What its editor can mend, or is made in: what waits for another or may not be made, it cannot.
	const mendable = $derived(
		!thing.refused ||
			thing.refused.code === 'preset_refused' ||
			!thing.in_preset ||
			Boolean(decision?.settings)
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
	const users = $derived(namedBy(preview, thing));
	const fields = $derived(namedFields(preview, lookup));
	const headers = $derived(
		thing.kind === 'webhook' && Array.isArray(thing.settings.headers)
			? (thing.settings.headers as string[])
			: []
	);
	const bodyTemplate = $derived(
		typeof thing.settings.body_template === 'string' ? thing.settings.body_template : null
	);

	function decide(change: Partial<PresetDecision>) {
		ondecide(decided(decisions, thing, change));
	}

	/** The header values with `value` for the header `name`; an empty one is none. */
	function withHeader(name: string, value: string): Record<string, string> {
		const values = { ...decision?.headers, [name]: value };
		return Object.fromEntries(Object.entries(values).filter(([, given]) => given !== ''));
	}

	function choose(value: string) {
		decide({ target: value as PresetTarget, id: null, overwrite: false, settings: null });
	}

	// What differs from the one here, as first seen; an overwrite takes the ticked ones.
	const differences = $derived(origin.differences);
	const differs = $derived(target === 'existing' && origin.status === 'different');
	// The settings of the one here come only to who may change it.
	const overwritable = $derived(origin.here !== null);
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

	/** The badge of where the thing stands: yellow only where something is to do or is
	 * overwritten. What is assigned or left out is never refused: such a reason is of the preview
	 * before. */
	const badge = $derived.by((): { label: string; tone: 'yellow' | 'note' | 'muted' } => {
		if (targetMissing(decision)) return { label: m.preset_state_target_missing(), tone: 'yellow' };
		if (target === 'map') return { label: m.preset_state_mapped(), tone: 'note' };
		if (target === 'skip') return { label: m.preset_state_skipped(), tone: 'muted' };
		if (thing.refused?.code === 'preset_unassigned')
			return { label: m.preset_state_waiting(), tone: 'yellow' };
		if (thing.refused?.code === 'preset_webhook_url_missing')
			return { label: m.preset_state_url_missing(), tone: 'yellow' };
		if (thing.refused) return { label: m.preset_state_refused(), tone: 'yellow' };
		if (target === 'create') return { label: m.preset_state_new(), tone: 'muted' };
		if (changing) return { label: m.preset_state_overwritten(), tone: 'yellow' };
		if (thing.status === 'different') return { label: m.preset_state_different(), tone: 'note' };
		return { label: m.preset_state_same(), tone: 'muted' };
	});

	/** What the import does with it, in words, and for which of the others. */
	const line = $derived.by(() => {
		const mapped = optionsOf(thing.kind, lookup, session.user?.id).find(
			(option) => option.value === decision?.id
		);
		const taken = differences.filter(ticked).length;
		const parts = [
			target === 'map'
				? mapped
					? m.preset_line_mapped({ name: mapped.label })
					: m.preset_line_map_open()
				: target === 'skip'
					? m.preset_line_skip()
					: thing.refused
						? reasonText(thing.refused)
						: target === 'create'
							? m.preset_line_create()
							: changing
								? m.preset_line_overwrite({
										count: formatNumber(taken),
										total: formatNumber(differences.length)
									})
								: thing.status === 'different'
									? m.preset_line_keep({ settings: formatList(differences.map(settingLabel)) })
									: m.preset_line_same()
		];
		if (users.length > 0) parts.push(m.preset_named_by({ names: formatList(users) }));
		const left = thing.skipped.length;
		if (left > 0)
			parts.push(
				left === 1
					? m.preset_line_skipped_one()
					: m.preset_line_skipped({ count: formatNumber(left) })
			);
		return parts.join(' · ');
	});

	// What the import makes or changes of a rule: active unless switched off.
	const acting = $derived(target === 'create' || changing);
</script>

<li>
	<div class="flex items-center">
		<button
			type="button"
			class="flex min-h-14 min-w-0 flex-1 items-center gap-2.5 py-2.5 pr-3 pl-4 text-left transition-colors hover:bg-secondary/60 focus-visible:-outline-offset-2"
			aria-expanded={open}
			aria-controls={open && (!fixed || thing.skipped.length > 0) ? `${uid}-more` : undefined}
			onclick={() => (open = !open)}
		>
			<ChevronRight
				class={[
					'size-4 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none',
					open && 'rotate-90 text-foreground'
				]}
				aria-hidden="true"
			/>
			<span class="flex min-w-0 flex-1 flex-col gap-0.5">
				<span class="flex flex-wrap items-center gap-x-2 gap-y-1">
					<span class="text-sm font-medium">{thing.name}</span>
					<Badge variant={badge.tone}>{badge.label}</Badge>
				</span>
				<span class="text-xs text-muted-foreground" id="{uid}-line">{line}</span>
			</span>
		</button>
		{#if thing.kind === 'rule'}
			<!-- Saved active unless switched off; held while the rule is not taken. -->
			<Switch
				class="mr-4 shrink-0"
				checked={acting && !thing.refused ? (decision?.enabled ?? true) : false}
				disabled={!acting || thing.refused !== null}
				onCheckedChange={(enabled) => decide({ enabled })}
				aria-label={m.preset_rule_active_of({ name: thing.name })}
			/>
		{/if}
	</div>

	{#if open && (!fixed || thing.skipped.length > 0)}
		<div id="{uid}-more" class="flex flex-col gap-3 pt-2 pr-4 pb-4 pl-10.5">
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
					<div class="flex flex-col gap-1 sm:max-w-sm">
						<PresetTargetPicker
							kind={thing.kind}
							{lookup}
							value={decision?.id ?? ''}
							label={m.preset_map_label({
								thing: `${KIND_NAMES[thing.kind]()} ${quoted(thing.name)}`
							})}
							onchange={(id) => decide({ target: 'map', id, overwrite: false })}
						/>
						<p class="text-meta text-muted-foreground">{m.preset_map_hint()}</p>
					</div>
				{/if}

				{#if differs && !overwritable}
					<p class="text-meta text-muted-foreground">{m.preset_keep_only()}</p>
				{:else if differs}
					<div class="flex flex-wrap items-center gap-2">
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
						<span class="text-meta text-muted-foreground">
							{changing ? m.preset_overwrite_hint() : m.preset_keep_hint()}
						</span>
					</div>
					{#if origin.here}
						<div
							class="grid grid-cols-[minmax(0,10rem)_minmax(0,1fr)_minmax(0,1fr)] text-sm"
							role="table"
							aria-label={m.preset_differences()}
						>
							<div role="row" class="contents text-xs font-medium text-muted-foreground">
								<span role="columnheader" class="border-b pr-2 pb-1.5">{m.preset_setting()}</span>
								<span role="columnheader" class="border-b pr-2 pb-1.5">{m.preset_here()}</span>
								<span role="columnheader" class="border-b pb-1.5">{m.preset_file()}</span>
							</div>
							{#each differences as setting (setting)}
								{@const taken = changing && ticked(setting)}
								<div role="row" class="contents">
									<span role="rowheader" class="border-b py-1.5 pr-2">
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
									<span
										role="cell"
										class={[
											'border-b py-1.5 pr-2 break-words',
											taken && 'text-muted-foreground line-through'
										]}
									>
										{settingValue(setting, { kind: thing.kind, settings: origin.here, fields })}
									</span>
									<span
										role="cell"
										class={[
											'border-b py-1.5 break-words',
											changing && !taken && 'text-muted-foreground line-through'
										]}
									>
										{settingValue(setting, {
											kind: thing.kind,
											settings: origin.settings,
											fields
										})}
									</span>
								</div>
							{/each}
						</div>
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
					{/if}
				{/if}

				{#if onedit && target === 'create' && mendable}
					<div class="flex flex-wrap items-center gap-2">
						<Button type="button" variant="outline" size="sm" onclick={onedit}>
							<Pencil aria-hidden="true" />
							{m.preset_edit()}
						</Button>
						<span class="text-meta text-muted-foreground">{m.preset_edit_hint()}</span>
					</div>
				{/if}

				{#if thing.kind === 'webhook' && target === 'create'}
					<div class="grid gap-3 sm:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
						<Field.Field>
							<Field.Label for="{uid}-url">{m.webhook_url()}</Field.Label>
							<Input
								id="{uid}-url"
								type="url"
								inputmode="url"
								autocomplete="off"
								aria-invalid={thing.refused?.code === 'preset_webhook_url_missing' || undefined}
								aria-describedby={thing.refused?.code === 'preset_webhook_url_missing'
									? `${uid}-line`
									: undefined}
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
											headers: withHeader(header, event.currentTarget.value)
										})}
								/>
							</Field.Field>
						{/each}
					</div>
					{#if bodyTemplate}
						<div class="flex flex-col gap-1">
							<span class="text-meta text-muted-foreground" aria-hidden="true">
								{m.preset_webhook_body()}
							</span>
							<!-- It scrolls: a region the keyboard reaches. -->
							<CodeBlock label={m.preset_webhook_body()} class="max-h-40">{bodyTemplate}</CodeBlock>
						</div>
					{/if}
					<p class="text-meta text-muted-foreground">{m.preset_webhook_note()}</p>
				{/if}

				{#if thing.kind === 'rule' && acting}
					<p class="text-meta text-muted-foreground">{m.preset_rule_active_line()}</p>
				{/if}
			{/if}

			{#if thing.skipped.length > 0}
				<ul class="flex flex-col gap-1 text-meta" aria-label={m.preset_skipped()}>
					{#each thing.skipped as skipped (skipped.setting)}
						<li class="flex flex-wrap gap-x-2">
							<span class="font-mono">{skipped.setting}</span>
							<span class="text-muted-foreground">{reasonText(skipped.reason)}</span>
						</li>
					{/each}
				</ul>
			{/if}
		</div>
	{/if}
</li>
