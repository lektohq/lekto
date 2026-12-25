<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import { untrack } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import DateInput from '#lib/components/DateInput.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { isIsoDay } from '#lib/dates.ts';
	import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		MAX_NOTE,
		PRESET_LABELS,
		PRESETS,
		presetDay,
		weekdayDate,
		type Preset
	} from '#lib/resubmission.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';

	type Named = components['schemas']['NamedOut'];
	type Schedule = components['schemas']['RuleDatesOut'];

	// "Wiedervorlegen" (docs/use/documents.md, "Resubmission and retention"): when (tomorrow, in
	// a week, in a month, a day of one's own, counted from the server's today) and a note; the day
	// with its weekday and the time of the daily run. Without a rule that reaches the document (`rules` empty) it says that
	// nothing happens on the day, with "Regel anlegen" (`ruleHref`), which saves nothing. For
	// many documents (`many`) day and note replace each one's resubmission. A document that has a
	// resubmission keeps its day (`day`) and its note (`note`) until one changes them; "Später" asks
	// the same with the note alone.
	let {
		open = $bindable(false),
		title,
		submitLabel,
		day: initialDay = null,
		note: initialNote = '',
		rules = null,
		ruleHref = null,
		many = null,
		action
	}: {
		open?: boolean;
		title: string;
		submitLabel: string;
		/** The day it starts with; null, or one that is past: in a week. */
		day?: string | null;
		/** The note it starts with. */
		note?: string;
		/** The rules on the resubmission that reach the document; null: not known (many). */
		rules?: readonly Named[] | null;
		/** The rule editor, filled in for a resubmission. */
		ruleHref?: string | null;
		/** How many documents it sets the day of. */
		many?: number | null;
		action: (day: string, note: string) => Promise<void>;
	} = $props();

	const uid = $props.id();
	let preset = $state<Preset>('week');
	let own = $state('');
	let note = $state('');
	let today = $state(serverDay.today());
	let schedule = $state<Schedule | null>(null);

	// It starts anew each time it opens, with the day and the note given.
	$effect(() => {
		if (!open) return;
		untrack(() => {
			today = serverDay.today();
			const given = initialDay !== null && initialDay >= today ? initialDay : null;
			preset = given ? 'date' : 'week';
			own = given ?? presetDay('week', today);
			note = initialNote;
		});
	});

	$effect(() => {
		if (!open || schedule) return;
		unwrap(api.GET('/api/v1/rules/dates')).then(
			(found) => (schedule = found),
			() => (schedule = null)
		);
	});

	const day = $derived(preset === 'date' ? own : presetDay(preset, today));
	const past = $derived(isIsoDay(day) && day < today);
	const valid = $derived(isIsoDay(day) && !past);
	const options = PRESETS.map((value) => ({ value, label: PRESET_LABELS[value]() }));
</script>

<FormDialog
	bind:open
	{title}
	{submitLabel}
	disabled={!valid}
	action={() => action(day, note.trim())}
>
	<Field.Field>
		<span id="{uid}-when" class="text-sm font-medium">{m.resubmit_when()}</span>
		<Segmented
			value={preset}
			{options}
			labelledby="{uid}-when"
			onchange={(value) => (preset = value as Preset)}
		/>
		{#if preset === 'date'}
			<DateInput
				label={m.resubmit_day()}
				value={own}
				min={today}
				invalid={!valid}
				describedby="{uid}-day"
				onchange={(value) => (own = value)}
				class="w-fit"
			/>
		{/if}
		<p id="{uid}-day" class="text-sm text-muted-foreground" aria-live="polite">
			{#if past}
				{m.reason_resubmission_in_past({ day: weekdayDate(day) })}
			{:else if valid && schedule}
				{m.resubmit_on_run({
					day: weekdayDate(day),
					time: schedule.time,
					zone: schedule.time_zone
				})}
			{:else if valid}
				{weekdayDate(day)}
			{/if}
		</p>
	</Field.Field>
	<Field.Field>
		<Field.Label for="{uid}-note">{m.resubmit_note()}</Field.Label>
		<Textarea id="{uid}-note" bind:value={note} maxlength={MAX_NOTE} rows={3} />
		<p class="self-end text-meta text-muted-foreground tabular-nums">
			{formatNumber(note.length)} / {formatNumber(MAX_NOTE)}
		</p>
	</Field.Field>
	{#if many !== null}
		<p class="text-sm text-muted-foreground">{m.resubmit_many()}</p>
	{/if}
	{#if rules && rules.length > 0}
		<p class="text-sm text-muted-foreground">
			{m.resubmit_rules({ rules: formatList(rules.map((rule) => quoted(rule.name))) })}
		</p>
	{:else if rules}
		<Alert.Root variant="note" role="status">
			<Info />
			<Alert.Description>
				<span>
					{m.resubmit_no_rule()}
					{#if ruleHref}
						<a href={ruleHref} class="font-medium underline underline-offset-2">
							{m.resubmit_create_rule()}
						</a>
					{/if}
				</span>
			</Alert.Description>
		</Alert.Root>
	{/if}
</FormDialog>
