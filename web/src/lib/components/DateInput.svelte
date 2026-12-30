<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-fields.md`.
	import CalendarIcon from '@lucide/svelte/icons/calendar';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { parseDate, parseDateTime, type DateValue } from '@internationalized/date';
	import { DatePicker } from 'bits-ui';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { FIELD, FIELD_HEIGHT } from '#lib/components/ui/field-look.ts';
	import { readIsoDay } from '#lib/dates.ts';
	import { disabledWhen } from '#lib/disabled-when.ts';
	import { getLocale, regionalLocale } from '#lib/i18n.ts';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';
	import { onChange } from '#lib/watch.svelte.ts';

	// A date in the language of the UI (web/DESIGN.md, "Fields"), not of the browser as the
	// native date input has it: day, month and year to type, and a calendar beside them. The
	// value is a day as the API writes it (`2026-10-26`), or '' for none. With `granularity`
	// `minute` hour and minute follow, and the value is the local date and time
	// (`2026-10-26T14:30`, as `min` and `max`).
	// A date typed in part is no date yet: the value is '' then, as if there were none, and
	// `onunreadable` tells the caller so as long as it is; left like that, the field says it.
	let {
		value = $bindable(''),
		id,
		label,
		min,
		max,
		granularity = 'day',
		disabled = false,
		invalid = false,
		describedby,
		class: className,
		onchange,
		onunreadable
	}: {
		value?: string;
		id?: string;
		/** The field's name for screen readers (the visible label stands beside it). */
		label: string;
		min?: string;
		max?: string;
		granularity?: 'day' | 'minute';
		disabled?: boolean;
		invalid?: boolean;
		/** The id of what says more about it: the error below it. */
		describedby?: string;
		class?: string;
		onchange?: (value: string) => void;
		onunreadable?: (unreadable: boolean) => void;
	} = $props();

	const partialId = $props.id();

	function toDate(text: string | undefined): DateValue | undefined {
		if (!text) return undefined;
		try {
			return granularity === 'minute'
				? parseDateTime(text.slice(0, 16))
				: parseDate(readIsoDay(text.slice(0, 10)) ?? '');
		} catch {
			return undefined;
		}
	}

	/** The value as this field writes it: the day, or the day with hour and minute. */
	function written(date: DateValue): string {
		const text = date.toString();
		return granularity === 'minute' ? text.slice(0, 16) : text.slice(0, 10);
	}

	const locale = regionalLocale(getLocale());

	// The field draws the parts of the field and the buttons of the calendar itself (`child`)
	// and names them after the library's attributes. What it announces after a choice ("Selected
	// Date: …") stays the library's.
	const PARTS: Record<string, () => string> = {
		day: m.date_part_day,
		month: m.date_part_month,
		year: m.date_part_year,
		hour: m.date_part_hour,
		minute: m.date_part_minute
	};
	/** The library's word for a part nobody has typed yet. */
	const EMPTY = 'Empty';

	// The library keeps the text of a part somebody was in, shows it with the next value too and
	// only then forgets it. A value chosen in the calendar or given from outside is read twice
	// therefore, one typed here (`own`) is not.
	let fresh = $state(0);
	let own: string | null = null;
	onChange(
		() => value,
		() => {
			if (value !== own) fresh++;
		}
	);

	// Some parts are typed, others not; once the field was left like that it says so (`told`), until
	// the date is whole or none.
	let partial = $state(false);
	let calendar = $state(false);
	closesOnBack(
		() => calendar,
		() => (calendar = false)
	);
	let within = $state(false);
	let told = $state(false);
	$effect(() => {
		if (!partial) told = false;
		else if (!within && !calendar) told = true;
	});

	function readParts(segments: readonly { part: string; value: string }[]) {
		// A part nobody has typed holds letters ("TT"), one that is typed its number.
		const typed = segments.filter(({ part }) => part in PARTS).map(({ value }) => /\d/.test(value));
		partial = typed.includes(true) && typed.includes(false);
	}

	$effect(() => {
		onunreadable?.(partial);
		return () => onunreadable?.(false);
	});
</script>

{#snippet calendarHead()}
	<DatePicker.PrevButton>
		{#snippet child({ props })}
			<button
				{...props}
				class="grid size-8 place-items-center rounded-lg hover:bg-secondary max-sm:size-11"
				aria-label={m.date_previous_month()}
			>
				<ChevronLeft class="size-4" aria-hidden="true" />
			</button>
		{/snippet}
	</DatePicker.PrevButton>
	<DatePicker.Heading class="text-sm font-medium" />
	<DatePicker.NextButton>
		{#snippet child({ props })}
			<button
				{...props}
				class="grid size-8 place-items-center rounded-lg hover:bg-secondary max-sm:size-11"
				aria-label={m.date_next_month()}
			>
				<ChevronRight class="size-4" aria-hidden="true" />
			</button>
		{/snippet}
	</DatePicker.NextButton>
{/snippet}

<DatePicker.Root
	bind:value={
		() => {
			void fresh;
			return toDate(value);
		},
		(next) => {
			value = next ? written(next) : '';
			own = calendar ? null : value;
			onchange?.(value);
		}
	}
	bind:open={calendar}
	{granularity}
	{locale}
	minValue={toDate(min)}
	maxValue={toDate(max)}
	{disabled}
	calendarLabel={label}
	weekdayFormat="short"
	fixedWeeks
>
	<DatePicker.Input
		{id}
		aria-label={label}
		aria-invalid={invalid || told || undefined}
		aria-describedby={[describedby, told && partialId].filter(Boolean).join(' ') || undefined}
		onfocusin={() => (within = true)}
		onfocusout={({ currentTarget, relatedTarget, target }) => {
			// A window that loses the focus leaves it with the part: the person is not done here.
			if (document.activeElement === target) return;
			within = relatedTarget instanceof Node && currentTarget.contains(relatedTarget);
		}}
		class={cn(
			FIELD,
			FIELD_HEIGHT,
			'flex items-center gap-0.5 pr-1.5 focus-within:border-ring',
			disabled && 'cursor-not-allowed opacity-50',
			className
		)}
	>
		{#snippet child({ props: field, segments })}
			<div {...field} {@attach () => readParts(segments)}>
				{#each segments as { part, value: text }, index (index)}
					<DatePicker.Segment {part}>
						{#snippet child({ props })}
							{const empty = $derived(props['aria-valuetext'] === EMPTY)}
							<span
								{...props}
								aria-label={PARTS[part]?.() ?? (props['aria-label'] as string | undefined)}
								aria-valuetext={empty
									? m.date_part_empty()
									: (props['aria-valuetext'] as string | undefined)}
								class={cn(
									'rounded-xs px-0.5 tabular-nums outline-none focus:bg-primary/15 focus:text-foreground',
									empty && 'text-muted-foreground',
									part === 'literal' && 'px-0 text-muted-foreground'
								)}
							>
								{text}
							</span>
						{/snippet}
					</DatePicker.Segment>
				{/each}
				<DatePicker.Trigger
					{@attach disabledWhen(disabled)}
					class="relative ml-auto grid size-8 place-items-center rounded-lg text-muted-foreground after:absolute after:-inset-1.5 enabled:hover:bg-secondary enabled:hover:text-foreground"
					aria-label={m.date_pick()}
				>
					<CalendarIcon class="size-4" aria-hidden="true" />
				</DatePicker.Trigger>
			</div>
		{/snippet}
	</DatePicker.Input>
	{#if told}<Field.Error id={partialId}>{m.date_partial()}</Field.Error>{/if}
	<DatePicker.Portal>
		<DatePicker.Content
			aria-label={m.date_pick()}
			sideOffset={6}
			collisionPadding={8}
			class="z-50 max-h-(--bits-floating-available-height) overflow-y-auto rounded-lg bg-popover p-3 text-popover-foreground shadow-md ring-1 ring-foreground/10"
		>
			<DatePicker.Calendar>
				{#snippet children({ months, weekdays })}
					<!-- A <div>, not a <header>. -->
					<DatePicker.Header>
						{#snippet child({ props })}
							<div {...props} class="flex items-center justify-between gap-2 pb-2">
								{@render calendarHead()}
							</div>
						{/snippet}
					</DatePicker.Header>
					{#each months as month (month.value.toString())}
						<DatePicker.Grid class="border-collapse">
							<DatePicker.GridHead>
								<DatePicker.GridRow class="flex">
									{#each weekdays as day, index (index)}
										<DatePicker.HeadCell
											class="w-9 text-xs font-normal text-muted-foreground max-sm:w-11"
										>
											{day}
										</DatePicker.HeadCell>
									{/each}
								</DatePicker.GridRow>
							</DatePicker.GridHead>
							<DatePicker.GridBody>
								{#each month.weeks as week, index (index)}
									<DatePicker.GridRow class="flex">
										{#each week as date (date.toString())}
											<DatePicker.Cell {date} month={month.value} class="p-0">
												<DatePicker.Day
													class="grid size-9 place-items-center rounded-lg text-sm tabular-nums hover:bg-secondary data-disabled:pointer-events-none data-disabled:opacity-50 data-outside-month:text-muted-foreground/60 data-selected:bg-primary data-selected:font-medium data-selected:text-primary-foreground data-today:ring-1 data-today:ring-primary/40 max-sm:size-11"
												/>
											</DatePicker.Cell>
										{/each}
									</DatePicker.GridRow>
								{/each}
							</DatePicker.GridBody>
						</DatePicker.Grid>
					{/each}
				{/snippet}
			</DatePicker.Calendar>
		</DatePicker.Content>
	</DatePicker.Portal>
</DatePicker.Root>
