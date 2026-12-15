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
	import { formatDate } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { END_LABELS, UNIT_LABELS, dateBaseLabel, describeDate } from '#lib/rules/describe.ts';
	import {
		ENDS,
		MAX_SHIFT,
		MIN_SHIFT,
		UNITS,
		checkDate,
		dateToApi,
		isDateBase,
		type DateNode,
		type DateSample,
		type End
	} from '#lib/rules/model.ts';

	type Schedule = components['schemas']['RuleDatesOut'];

	// The trigger `date` of a rule: which date of a document, shifted before or after it, then to
	// the end of a month, quarter or year; a line says it in words with the time of the daily run,
	// and, as the server counts it, the document whose day comes next (in `spaceId`, a space
	// rule's), or the one whose day passed last. That document is told to the form (`sample`), whose
	// templates preview with it. The same block is a retention period (`purpose` `retention`, at a
	// type, a type group or a tag): from the document date, the day it came in or a date field
	// only, with the line in words alone; and the day of the step that sets the resubmission
	// (`resubmission`), which may count from the day the rule runs too.
	let {
		date,
		lookup,
		spaceId = null,
		purpose = 'rule',
		error,
		errorId,
		fault = 'field',
		sample = $bindable(null)
	}: {
		date: DateNode;
		lookup: { fields: readonly FieldDefinition[] };
		spaceId?: string | null;
		/** The trigger of a rule, a retention period, or the day of a resubmission step. */
		purpose?: 'rule' | 'retention' | 'resubmission';
		error?: string;
		/** The id of the error where another part shows it (a step's row); else it stands below. */
		errorId?: string;
		/** What the error is about: the date chosen (`field`) or the shift (`shift`). */
		fault?: 'field' | 'shift';
		/** The document whose day comes next, or whose day passed last; none while unknown. */
		sample?: DateSample | null;
	} = $props();
	const rule = $derived(purpose === 'rule');
	const uid = $props.id();
	const describedBy = $derived(error ? (errorId ?? `${uid}-error`) : undefined);

	const NONE = 'none';

	// The bases: the document date, the day it came in, but for a period the resubmission and the
	// retention date, for a resubmission step the day the rule runs, each date field, each
	// period's start and end. A field's option is `field:<id>`, a period's `field:<id>:start` or
	// `:end`.
	const bases = $derived([
		{ value: 'document_date', label: m.rule_date_base_document_date() },
		{ value: 'added', label: m.rule_date_base_added() },
		...(purpose !== 'retention'
			? [
					{ value: 'resubmission', label: m.rule_date_base_resubmission() },
					{ value: 'retention', label: m.rule_date_base_retention() }
				]
			: []),
		...(purpose === 'resubmission'
			? [{ value: 'run_day', label: m.rule_date_base_run_day() }]
			: []),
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
		if (
			value === 'document_date' ||
			value === 'added' ||
			value === 'resubmission' ||
			value === 'retention' ||
			value === 'run_day'
		) {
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

	// With the trigger gone, no document is left for the form.
	$effect(() => () => {
		sample = null;
	});

	let schedule = $state<Schedule | null>(null);
	$effect(() => {
		if (!rule) return;
		unwrap(api.GET('/api/v1/rules/dates')).then(
			(found) => (schedule = found),
			() => (schedule = null)
		);
	});

	// The document whose day comes next, asked anew whenever the trigger or the space changes;
	// none while the trigger is not complete.
	const begin = latest();
	$effect(() => {
		if (!rule) return;
		const complete = checkDate(date, lookup.fields) === null;
		const body = { date: dateToApi(date), space_id: spaceId };
		const current = begin();
		if (!complete) {
			sample = null;
			return;
		}
		unwrap(api.POST('/api/v1/rules/dates/sample', { body })).then(
			(found) => {
				if (current()) sample = found ?? null;
			},
			() => {
				if (current()) sample = null;
			}
		);
	});
</script>

<div class={['flex flex-col gap-4 rounded-xl border bg-muted/40 p-3', rule && 'sm:ml-7']}>
	<div class="grid gap-3 sm:grid-cols-[7rem_minmax(0,1fr)] sm:items-center">
		<Field.Label for="{uid}-base">{m.rule_date_base()}</Field.Label>
		<Select
			id="{uid}-base"
			aria-invalid={(Boolean(error) && fault === 'field') || undefined}
			aria-describedby={describedBy}
			value={baseValue}
			options={bases}
			onchange={chooseBase}
		/>
		<span id="{uid}-when" class="text-sm font-medium">{m.rule_date_when()}</span>
		<div class="flex flex-wrap items-center gap-2">
			<Segmented
				value={date.direction}
				options={directions}
				labelledby="{uid}-when"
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
					aria-describedby={describedBy}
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
		<span id="{uid}-end" class="text-sm font-medium">{m.rule_date_end_of()}</span>
		<Segmented
			class="w-fit"
			value={date.endOf ?? NONE}
			options={ends}
			labelledby="{uid}-end"
			onchange={(value) => (date.endOf = value === NONE ? null : (value as End))}
		/>
	</div>
	{#if error && !errorId}<Field.Error id="{uid}-error">{error}</Field.Error>{/if}
	{#if !rule}
		<p class="text-sm text-muted-foreground" aria-live="polite">
			{purpose === 'retention'
				? m.retention_period_line({ when: summary })
				: m.resubmission_step_line({ when: summary })}
		</p>
	{:else}
		<Alert.Root variant="note" role="status">
			<Info />
			<Alert.Description>
				<span>
					{schedule
						? m.rule_date_runs({ when: summary, time: schedule.time, zone: schedule.time_zone })
						: summary}
				</span>
				{#if sample}
					{@const words = {
						title: sample.title,
						base: dateBaseLabel(date, lookup),
						day: formatDate(sample.day),
						reached: formatDate(sample.reached)
					}}
					<span>
						{sample.passed ? m.rule_date_sample_passed(words) : m.rule_date_sample(words)}
					</span>
				{/if}
			</Alert.Description>
		</Alert.Root>
		<p class="text-sm text-muted-foreground">{m.rule_date_hint()}</p>
	{/if}
</div>
