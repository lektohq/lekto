<script lang="ts">
	import StatTile from '#lib/components/StatTile.svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import { causeText, emptyText } from '#lib/computed.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatMoment, formatNumber } from '#lib/i18n.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	type Computed = components['schemas']['ComputedValueOut'];

	// The tab "Werte" of a template field's editor (web/DESIGN.md, "Master data tabs"): how many
	// documents have a value and how many of its types are empty, when Lekto last computed one,
	// and the latest values on documents the user reads: the value or "leer" with what its
	// template misses, when and why Lekto computed it. No verdicts: no model reads the field.
	let {
		field,
		valued,
		applies
	}: {
		field: FieldDefinition;
		/** Of every user, null while not known: the documents with a value, those of its types. */
		valued: number | null;
		applies: number | null;
	} = $props();

	let latest = $state<Computed[] | null>(null);
	let fields = $state<FieldDefinition[]>([]);
	let problem = $state<string | null>(null);

	async function load(id: string, current: () => boolean) {
		problem = null;
		try {
			const [found, all] = await Promise.all([
				unwrap(api.GET('/api/v1/fields/{id}/computed', { params: { path: { id } } })),
				// For the names of the fields a person changed; without them their keys.
				unwrap(api.GET('/api/v1/fields')).catch(() => [])
			]);
			if (!current()) return;
			[latest, fields] = [found.latest, all];
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	$effect(() => {
		const id = field.id;
		let current = true;
		latest = null;
		void load(id, () => current);
		return () => {
			current = false;
		};
	});

	/** What a person changed, by its name; a field by the field's. */
	const label = (part: string) => fieldLabel(part, { fields });
	const last = $derived(latest?.[0]?.computed_at ?? null);
	const figure = (count: number | null) => (count === null ? '–' : formatNumber(count));
	const without = $derived(
		valued === null || applies === null ? null : Math.max(applies - valued, 0)
	);
	const stats = $derived([
		{ value: figure(valued), label: m.computed_with_value() },
		{ value: figure(without), label: m.computed_empty() },
		{ value: last ? formatMoment(last, 'short') : '–', label: m.computed_last() }
	]);
</script>

<div class="flex flex-col gap-4">
	<div class="flex items-center gap-1">
		<p class="text-sm font-medium">{m.computed_values_title()}</p>
		<InfoHint text={m.computed_values_hint()} about={m.computed_values_title()} />
	</div>
	<div class="grid grid-cols-2 gap-2 sm:grid-cols-3">
		{#each stats as stat (stat.label)}<StatTile {...stat} kind="value" />{/each}
	</div>

	<div class="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
		<p class="text-sm font-medium">{m.computed_latest()}</p>
		<span class="text-meta text-muted-foreground">{m.computed_values_seen()}</span>
	</div>
	{#if problem}
		<LoadProblem {problem} onretry={() => load(field.id, () => true)} />
	{/if}
	{#if latest === null}
		{#if !problem}
			<div class="flex flex-col gap-2" role="status" aria-label={m.loading()}>
				<Skeleton class="h-12 w-full" />
				<Skeleton class="h-12 w-full" />
			</div>
		{/if}
	{:else if latest.length === 0}
		<EmptyNote size="line">{m.computed_none()}</EmptyNote>
	{:else}
		<ul class="flex flex-col divide-y border-t">
			{#each latest as item (item.document_id)}
				{const empty = $derived(item.value === null)}
				<li class="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 gap-y-0.5 py-2.5">
					<BeamTitle
						title={item.title}
						class="min-w-0 text-sm"
						onview={() =>
							openBeam(
								(latest ?? []).map((each) => each.document_id),
								item.document_id,
								field.name
							)}
					/>
					<span class="justify-self-end text-sm font-semibold tabular-nums">
						{#if empty}
							<Badge variant="yellow">{m.computed_empty()}</Badge>
						{:else}
							{fieldText(item.value, field)}
						{/if}
					</span>
					<span class="text-meta text-muted-foreground tabular-nums">
						{formatMoment(item.computed_at, 'short')}
					</span>
					<span class="justify-self-end text-right text-meta text-muted-foreground">
						{(empty && emptyText(item.empty)) || causeText(item, label)}
					</span>
				</li>
			{/each}
		</ul>
	{/if}
</div>
