<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { isoDayLocal } from '#lib/dates.ts';
	import { formatDate } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { baseOf, reachedDay, sampleQuery } from '#lib/rules/dates.ts';
	import { END_LABELS, UNIT_LABELS, dateBaseLabel, describeDate } from '#lib/rules/describe.ts';
	import {
		ENDS,
		MAX_SHIFT,
		MIN_SHIFT,
		UNITS,
		isDateBase,
		type DateNode,
		type End
	} from '#lib/rules/model.ts';

	type Listed = components['schemas']['ListedDocument'];
	type Schedule = components['schemas']['RuleDatesOut'];

	// The trigger `date` of a rule: which date of a document, shifted before or after it, then to
	// the end of a month, quarter or year; a line says it in words with the time of the daily run,
	// and what the next document whose date comes (in `spaceId`, a space rule's) reaches.
	let {
		date,
		lookup,
		spaceId = null,
		error,
		fault = 'field'
	}: {
		date: DateNode;
		lookup: Lookup;
		spaceId?: string | null;
		error?: string;
		/** What the error is about: the date chosen (`field`) or the shift (`shift`). */
		fault?: 'field' | 'shift';
	} = $props();

	const NONE = 'none';

	// The bases: the document date, the day it came in, each date field, each period's start
	// and end. A field's option is `field:<id>`, a period's `field:<id>:start` or `:end`.
	const bases = $derived([
		{ value: 'document_date', label: m.rule_date_base_document_date() },
		{ value: 'added', label: m.rule_date_base_added() },
		...lookup.fields.filter(isDateBase).flatMap((field) =>
			field.data_type === 'period'
				? (['start', 'end'] as const).map((bound) => ({
						value: `field:${field.id}:${bound}`,
						label: dateBaseLabel({ base: 'field', fieldId: field.id, bound }, lookup)
					}))
				: [{ value: `field:${field.id}`, label: field.name }]
		)
	]);
	const baseValue = $derived(
		date.base !== 'field'
			? date.base
			: `field:${date.fieldId ?? ''}${date.bound ? `:${date.bound}` : ''}`
	);

	function chooseBase(value: string) {
		if (value === 'document_date' || value === 'added') {
			date.base = value;
			date.fieldId = null;
			date.bound = null;
			return;
		}
		const [, id, bound] = value.split(':');
		date.base = 'field';
		date.fieldId = id;
		date.bound = bound === 'start' || bound === 'end' ? bound : null;
	}

	const directions = [
		{ value: 'on', label: m.rule_date_on_day() },
		{ value: 'before', label: m.rule_date_before_label() },
		{ value: 'after', label: m.rule_date_after_label() }
	];
	const units = UNITS.map((unit) => ({ value: unit, label: UNIT_LABELS[unit]() }));
	const ends = [
		{ value: NONE, label: m.rule_date_end_none() },
		...ENDS.map((end) => ({ value: end, label: END_LABELS[end]() }))
	];

	const summary = $derived(describeDate(date, lookup));

	let schedule = $state<Schedule | null>(null);
	$effect(() => {
		unwrap(api.GET('/api/v1/rules/dates')).then(
			(found) => (schedule = found),
			() => (schedule = null)
		);
	});

	// The next document whose date comes, fetched anew when the base or the space changes.
	let sample = $state<Listed | null>(null);
	const begin = latest();
	$effect(() => {
		const query = sampleQuery(date, isoDayLocal(new Date()), spaceId);
		if (date.base === 'field' && !date.fieldId) {
			sample = null;
			return;
		}
		const current = begin();
		unwrap(api.GET('/api/v1/documents', { params: { query: query as never } })).then(
			(page) => {
				if (current()) sample = page.items[0] ?? null;
			},
			() => {
				if (current()) sample = null;
			}
		);
	});

	const sampleBase = $derived(sample ? baseOf(sample, date) : null);
	const sampleDay = $derived(sampleBase ? reachedDay(sampleBase, date) : null);
	const passed = $derived(sampleDay !== null && sampleDay < isoDayLocal(new Date()));
</script>

<div class="flex flex-col gap-4 rounded-xl border bg-muted/40 p-3 sm:ml-7">
	<div class="grid gap-3 sm:grid-cols-[7rem_minmax(0,1fr)] sm:items-center">
		<Field.Label for="rule-date-base">{m.rule_date_base()}</Field.Label>
		<Select
			id="rule-date-base"
			aria-invalid={(Boolean(error) && fault === 'field') || undefined}
			aria-describedby={error ? 'rule-date-error' : undefined}
			value={baseValue}
			options={bases}
			onchange={chooseBase}
		/>
		<span id="rule-date-when" class="text-sm font-medium">{m.rule_date_when()}</span>
		<div class="flex flex-wrap items-center gap-2">
			<Segmented
				value={date.direction}
				options={directions}
				labelledby="rule-date-when"
				onchange={(value) => (date.direction = value as DateNode['direction'])}
			/>
			{#if date.direction !== 'on'}
				<Input
					type="number"
					class="w-24"
					min={MIN_SHIFT}
					max={MAX_SHIFT}
					aria-label={m.rule_date_count()}
					aria-invalid={(Boolean(error) && fault === 'shift') || undefined}
					aria-describedby={error ? 'rule-date-error' : undefined}
					value={String(date.count)}
					oninput={(event) => (date.count = Number(event.currentTarget.value))}
				/>
				<Segmented
					value={date.unit}
					options={units}
					label={m.rule_date_unit()}
					onchange={(value) => (date.unit = value as DateNode['unit'])}
				/>
			{/if}
		</div>
		<span id="rule-date-end" class="text-sm font-medium">{m.rule_date_end_of()}</span>
		<Segmented
			class="w-fit"
			value={date.endOf ?? NONE}
			options={ends}
			labelledby="rule-date-end"
			onchange={(value) => (date.endOf = value === NONE ? null : (value as End))}
		/>
	</div>
	{#if error}<Field.Error id="rule-date-error">{error}</Field.Error>{/if}
	<Alert.Root variant="note" role="status">
		<Info />
		<Alert.Description>
			<span>
				{schedule
					? m.rule_date_runs({ when: summary, time: schedule.time, zone: schedule.time_zone })
					: summary}
			</span>
			{#if sample && sampleBase && sampleDay}
				<span>
					{passed
						? m.rule_date_sample_passed({
								title: sample.title,
								base: dateBaseLabel(date, lookup),
								day: formatDate(sampleBase),
								reached: formatDate(sampleDay)
							})
						: m.rule_date_sample({
								title: sample.title,
								base: dateBaseLabel(date, lookup),
								day: formatDate(sampleBase),
								reached: formatDate(sampleDay)
							})}
				</span>
			{/if}
		</Alert.Description>
	</Alert.Root>
	<p class="text-sm text-muted-foreground">{m.rule_date_hint()}</p>
</div>
