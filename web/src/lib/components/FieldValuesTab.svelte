<script lang="ts">
	import type { components } from '#lib/api/schema.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import VerdictBar, { VERDICT_TONES, type Verdicts } from '#lib/components/VerdictBar.svelte';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	type FieldValues = components['schemas']['FieldValuesOut'];
	type Kind = keyof Verdicts;

	// The tab "Werte" of a field's editor (web/DESIGN.md, "Master data tabs"): what people made of
	// the values the automation read for it in the last days, as four numbers and their bar, and
	// the latest values on documents the user reads: what was read (→ what a person kept), the
	// passage the model quoted, the verdict and the document as a link.
	let { field, values }: { field: FieldDefinition; values: FieldValues } = $props();

	const KINDS: { kind: Kind; label: () => string }[] = [
		{ kind: 'taken', label: m.automation_verdict_taken },
		{ kind: 'accepted', label: m.automation_verdict_accepted },
		{ kind: 'corrected', label: m.automation_verdict_corrected },
		{ kind: 'added', label: m.field_values_added }
	];
	const verdicts = $derived({
		taken: values.counts.taken ?? 0,
		accepted: values.counts.accepted ?? 0,
		corrected: values.counts.corrected ?? 0,
		added: values.counts.added ?? 0
	});
	const total = $derived(verdicts.taken + verdicts.accepted + verdicts.corrected + verdicts.added);
	const counts = $derived(
		m.automation_field_counts({
			taken: formatNumber(verdicts.taken),
			accepted: formatNumber(verdicts.accepted),
			corrected: formatNumber(verdicts.corrected),
			added: formatNumber(verdicts.added)
		})
	);
	const days = $derived(Math.round((Date.now() - new Date(values.since).getTime()) / 86_400_000));

	/** A value as the field shows it; a dash for none. */
	const shown = (value: unknown) =>
		value === null || value === undefined ? '–' : fieldText(value, field);
	const kindOf = (verdict: string): Kind | null =>
		verdict in VERDICT_TONES ? (verdict as Kind) : null;
</script>

<div class="flex flex-col gap-4">
	<div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
		<p class="text-sm font-medium">{m.field_values_title()}</p>
		<span class="text-meta text-muted-foreground tabular-nums">
			{m.field_values_since({ days: formatNumber(days) })}
		</span>
	</div>
	<dl class="grid grid-cols-2 gap-2 sm:grid-cols-4">
		{#each KINDS as { kind, label } (kind)}
			<div class="flex flex-col gap-0.5 rounded-lg border px-3 py-2">
				<dt class="order-2 flex items-center gap-1.5 text-meta text-muted-foreground">
					<span aria-hidden="true" class={cn('size-2.5 shrink-0 rounded-xs', VERDICT_TONES[kind])}
					></span>
					{label()}
				</dt>
				<dd class="order-1 text-lg tabular-nums">{formatNumber(verdicts[kind])}</dd>
			</div>
		{/each}
	</dl>
	{#if total > 0}
		<VerdictBar {verdicts} label={counts} class="h-2" />
	{/if}

	<p class="mt-2 text-sm font-medium">{m.field_values_latest()}</p>
	{#if values.latest.length === 0}
		<EmptyNote size="line">{m.field_values_none()}</EmptyNote>
	{:else}
		<ul class="flex flex-col divide-y border-t">
			{#each values.latest as item (item.document_id)}
				{@const kind = kindOf(item.verdict)}
				<li class="flex flex-col gap-1 py-2.5">
					<div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
						<span class="text-sm font-semibold tabular-nums">
							{#if item.verdict === 'corrected' || item.verdict === 'added'}
								<span class={cn(item.read === null && 'text-muted-foreground')}>
									{shown(item.read)}
								</span>
								<span aria-hidden="true">→</span>
								<span class="sr-only">{m.field_values_to()}</span>
								{shown(item.kept)}
							{:else}
								{shown(item.kept ?? item.read)}
							{/if}
						</span>
						{#if kind}
							<span class="inline-flex items-center gap-1.5 text-meta text-muted-foreground">
								<span
									aria-hidden="true"
									class={cn('size-2.5 shrink-0 rounded-xs', VERDICT_TONES[kind])}
								></span>
								{KINDS.find((entry) => entry.kind === kind)?.label()}
							</span>
						{/if}
					</div>
					{#if item.quote}
						<q class="truncate font-mono text-xs text-muted-foreground">{item.quote}</q>
					{/if}
					<span class="flex min-w-0 items-baseline gap-1.5 text-sm">
						<BeamTitle
							title={item.title}
							class="min-w-0"
							onview={() =>
								openBeam(
									values.latest.map((each) => each.document_id),
									item.document_id,
									field.name
								)}
						/>
						{#if item.document_date}
							<span class="shrink-0 text-muted-foreground">{formatDate(item.document_date)}</span>
						{/if}
					</span>
				</li>
			{/each}
		</ul>
	{/if}
</div>
