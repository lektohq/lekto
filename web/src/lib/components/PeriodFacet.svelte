<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import type { components } from '#lib/api/schema.ts';
	import { isoYear, localDay, pad2 } from '#lib/dates.ts';
	import {
		monthPeriod,
		periodOf,
		quickPick,
		RELATIVE_PERIODS,
		yearPeriod,
		type Filters
	} from '#lib/filters.ts';
	import { disabledWhen } from '#lib/disabled-when.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';
	import Chip from '#lib/components/Chip.svelte';
	import { QUICK_PICKS } from '#lib/period-label.ts';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import { mergeProps } from 'bits-ui';

	type Period = Pick<Filters, 'dateFrom' | 'dateTo' | 'period'>;
	type Year = components['schemas']['YearCount'];

	// The period of the document date (web/DESIGN.md, "Filter bar"): the quick picks in one row,
	// then a bar for every year from the oldest with documents to this one, as high as the
	// documents it holds; the years before the last gap of five years or more without documents,
	// and those beyond the last twenty, stand in one bar "Früher" before the others, no higher
	// than the highest year. A tap on a bar chooses its year (on "Früher" its years), a tap on
	// another one then the years from the one to the other; a chosen year (or the year of a
	// chosen month) shows its months as bars to choose from; a second tap lets a choice go. On a
	// phone two handles under the bars choose the years instead. `showCounts`: not while
	// searching; the bars of the years and of the months then stand alike. A quick pick moves
	// with the day, a year means its year: "Letztes Jahr" and the bar of that year are two choices,
	// though the same days today.
	let {
		years,
		archive = [],
		undated,
		period,
		showCounts,
		onchange
	}: {
		/** The years of the choice, each with its documents and months. */
		years: readonly Year[];
		/** The years of the whole archive with documents: the axis spans them whatever else is
		 * chosen. */
		archive?: readonly number[];
		undated: number;
		period: Period;
		showCounts: boolean;
		onchange: (next: Period) => void;
	} = $props();

	const NONE: Period = { dateFrom: null, dateTo: null, period: null };
	const days = $derived(periodOf(period));
	// The days chosen as such; none while a quick pick stands.
	const chosen = $derived(period.period ? null : days);
	const fixed = (days: Pick<Filters, 'dateFrom' | 'dateTo'>): Period => ({ ...days, period: null });
	/** The whole years from `from` to `to`. */
	const span = (from: number, to: number): Period =>
		fixed({
			dateFrom: yearPeriod(Math.min(from, to)).dateFrom,
			dateTo: yearPeriod(Math.max(from, to)).dateTo
		});

	// The years chosen as whole years (`periodOf`): one, or from one to another; null for
	// anything else.
	const range = $derived<[number, number] | null>(
		chosen?.kind === 'year'
			? [chosen.year, chosen.year]
			: chosen?.kind === 'years'
				? [chosen.from, chosen.to]
				: null
	);

	const chosenYear = (year: number) => range !== null && range[0] <= year && year <= range[1];

	const thisYear = $derived(Number(serverDay.today().slice(0, 4)));
	const counts = $derived(new Map(years.map((year) => [year.year, year.count])));
	/** Years without documents between two years with documents from which the years before them
	 * stand in one bar "Früher". */
	const EARLIER_GAP = 5;
	/** The most years that stand as bars of their own; older ones go to "Früher" too, gap or
	 * none. */
	const MOST_YEARS = 20;
	// The bar "Früher": the years of the archive before the last such gap or before the last
	// `MOST_YEARS`, whichever reaches further, from the oldest to the year before the axis, with
	// the documents of the choice in them; null where neither leaves a year of the archive.
	const earlier = $derived.by(() => {
		const known = [...new Set([...archive, ...years.map((year) => year.year)])].sort(
			(one, other) => one - other
		);
		if (known.length === 0) return null;
		const after = known.findLastIndex(
			(year, index) => index > 0 && year - known[index - 1] - 1 >= EARLIER_GAP
		);
		const last = Math.max(thisYear, ...known, ...(range ?? []));
		const to = Math.max(after < 0 ? -Infinity : known[after] - 1, last - MOST_YEARS);
		if (to < known[0]) return null;
		const count = years
			.filter((year) => year.year <= to)
			.reduce((sum, year) => sum + year.count, 0);
		return { from: known[0], to, count };
	});
	// Every year from the oldest with documents in the archive (or chosen) to this one; with
	// "Früher", from the year after its years.
	const axis = $derived.by(() => {
		const known = [...archive, ...years.map((year) => year.year), ...(range ?? [])];
		if (known.length === 0) return [];
		const first = earlier ? earlier.to + 1 : Math.min(...known);
		const last = Math.max(thisYear, ...known);
		return Array.from({ length: last - first + 1 }, (_, index) => first + index);
	});
	// The places of the bars, for the keyboard and the handles: "Früher" in the place of its last
	// year, the one before the axis, then the years of the axis.
	const places = $derived(earlier ? [earlier.to, ...axis] : axis);
	/** The place of a year: its own on the axis, "Früher" for one before it. */
	const placeOf = (year: number) => (earlier && year <= earlier.to ? earlier.to : year);
	// The scale of the bars: the most documents of a year on the axis. "Früher" sets none and
	// stands no higher than that.
	const most = $derived(
		Math.max(
			1,
			...years.filter((year) => !earlier || year.year > earlier.to).map((year) => year.count)
		)
	);
	// "Früher" stands chosen while the chosen years reach into its years, also those of an old
	// address that lie before the axis; its own years exactly let go on a tap.
	const earlierChosen = $derived(earlier !== null && range !== null && range[0] <= earlier.to);
	// Its name, "Früher, 1950 bis 2009", and with the count as a year names its bar.
	const earlierName = $derived(
		earlier ? m.facet_earlier({ from: String(earlier.from), to: String(earlier.to) }) : ''
	);
	const earlierLabel = $derived(
		earlier && showCounts
			? m.facet_earlier_count({
					from: String(earlier.from),
					to: String(earlier.to),
					count: formatNumber(earlier.count)
				})
			: earlierName
	);
	/** The height of the bar of the month with the most documents, in pixels. */
	const MONTH_HEIGHT = 32;
	/** The height of a bar with documents while the counts are hidden, as a share of the
	 * highest. */
	const WITHOUT_COUNTS = 0.4;
	// The columns of the bars and the marks: "Früher" and a gap of its own, then a column for
	// each year of the axis.
	const APART = 6;
	const columns = $derived(
		`${earlier ? `minmax(0, 1fr) ${APART}px ` : ''}repeat(${axis.length}, minmax(0, 1fr))`
	);

	function pick(year: number) {
		if (range && range[0] === range[1] && !earlierChosen) {
			onchange(year === range[0] ? NONE : span(range[0], year));
			return;
		}
		// Anything else (none, a month, a span, a quick pick, "Früher"): this year alone.
		onchange(fixed(yearPeriod(year)));
	}
	/** "Früher": its years, from the oldest of the archive to the one before the axis; a second
	 * tap lets them go. */
	function pickEarlier() {
		if (earlier === null) return;
		const exact = range !== null && range[0] === earlier.from && range[1] === earlier.to;
		onchange(exact ? NONE : span(earlier.from, earlier.to));
	}

	// The bar the keyboard reaches: the first chosen one, else this year's; arrows move along,
	// from "Früher" on.
	let focused = $state<number | null>(null);
	const tabbable = $derived(
		focused !== null && places.includes(focused)
			? focused
			: range
				? placeOf(range[0])
				: places[places.length - 1]
	);
	let bars = $state<HTMLElement | null>(null);
	function step(event: KeyboardEvent, place: number) {
		const next = {
			ArrowLeft: place - 1,
			ArrowRight: place + 1,
			Home: places[0],
			End: places[places.length - 1]
		}[event.key];
		if (next === undefined || next < places[0] || next > places[places.length - 1]) return;
		event.preventDefault();
		focused = next;
		bars
			?.querySelector<HTMLElement>(
				next === earlier?.to ? '[data-earlier]' : `[data-year="${next}"]`
			)
			?.focus();
	}

	// The year whose months show: the chosen one alone, or that of the chosen month.
	const focus = $derived(
		range && range[0] === range[1]
			? range[0]
			: chosen?.kind === 'month'
				? Number(chosen.month.slice(0, 4))
				: null
	);
	const months = $derived.by(() => {
		if (focus === null) return [];
		const monthCounts = new Map(
			(years.find((year) => year.year === focus)?.months ?? []).map((entry) => [
				entry.month,
				entry.count
			])
		);
		return Array.from({ length: 12 }, (_, index) => {
			const month = `${isoYear(focus)}-${pad2(index + 1)}`;
			const date = localDay(`${month}-01`);
			return {
				month,
				count: monthCounts.get(month) ?? 0,
				letter: formatDate(date, { month: 'narrow' }),
				name: formatDate(date, { month: 'long', year: 'numeric' })
			};
		});
	});
	const monthMost = $derived(Math.max(1, ...months.map((month) => month.count)));

	// The handles of a phone: the places they stand at while one drags, else those of the chosen
	// years, else the ends (every year).
	let dragging = $state<{ from: number; to: number } | null>(null);
	const handles = $derived(
		dragging ?? {
			from: range ? placeOf(range[0]) : places[0],
			to: range ? placeOf(range[1]) : places[places.length - 1]
		}
	);
	/** Whether a place lies between the handles while they choose. */
	const between = (place: number) =>
		handles.from <= place && place <= handles.to && (dragging !== null || range !== null);
	// The gap after "Früher" on the track: its own column and one more gap between columns
	// (`gap-0.5`).
	const lead = $derived(earlier ? APART + 2 : 0);
	// Where the axis begins, from the left edge: the column of "Früher", its gap and the gaps
	// between the columns (`gap-0.5`).
	const reach = $derived(`calc((100% - ${APART}px) / ${places.length} + ${lead}px)`);
	// A handle stands under the middle of its place's bar.
	function at(place: number) {
		const index = place - places[0];
		const share = (index + 0.5) / places.length;
		return `calc((100% - ${lead}px) * ${share} + ${index > 0 ? lead : 0}px)`;
	}
	let track = $state<HTMLElement | null>(null);
	/** Sets the years of the handles' places; at both ends every year counts, the undated ones
	 * too. On "Früher" the start means the oldest year of the archive (a start that stays where
	 * the chosen years put it keeps their first year), the end the year before the axis. */
	function settle(from: number, to: number) {
		dragging = null;
		const all =
			Math.min(from, to) === places[0] && Math.max(from, to) === places[places.length - 1];
		const first =
			range && from === placeOf(range[0]) ? range[0] : from === earlier?.to ? earlier.from : from;
		onchange(all ? NONE : span(first, to));
	}
	function placeAt(clientX: number): number {
		const box = track!.getBoundingClientRect();
		const x = clientX - box.left;
		const width = (box.width - lead) / places.length;
		// "Früher" reaches to the middle of the gap after it.
		if (earlier && x < width + lead / 2) return places[0];
		const index = Math.floor((x - lead) / width);
		return places[0] + Math.min(places.length - 1, Math.max(earlier ? 1 : 0, index));
	}
	/** A handle follows the finger along the bars; let go, it sets the years. A tap without a move
	 * changes nothing (a quick pick or a month stands with the handles at the ends). With both
	 * handles on one year, the one on top may be either: the first move says which, a move to
	 * the left the start, to the right the end. */
	function drag(which: 'from' | 'to', event: PointerEvent) {
		const handle = event.currentTarget as HTMLElement;
		handle.setPointerCapture(event.pointerId);
		const start = { ...handles };
		let moving: 'from' | 'to' | null = start.from === start.to ? null : which;
		const move = (moved: PointerEvent) => {
			const place = placeAt(moved.clientX);
			if (moving === null) {
				if (place === start.from) return;
				moving = place < start.from ? 'from' : 'to';
			}
			dragging =
				moving === 'from'
					? { from: Math.min(place, start.to), to: start.to }
					: { from: start.from, to: Math.max(place, start.from) };
		};
		const end = () => {
			handle.removeEventListener('pointermove', move);
			handle.removeEventListener('pointerup', end);
			handle.removeEventListener('pointercancel', end);
			const now = dragging;
			dragging = null;
			if (now !== null && (now.from !== start.from || now.to !== start.to)) {
				settle(now.from, now.to);
			}
		};
		handle.addEventListener('pointermove', move);
		handle.addEventListener('pointerup', end);
		handle.addEventListener('pointercancel', end);
	}
	function nudge(which: 'from' | 'to', event: KeyboardEvent) {
		const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key];
		const edge = { Home: places[0], End: places[places.length - 1] }[event.key];
		if (by === undefined && edge === undefined) return;
		event.preventDefault();
		const place = edge ?? handles[which] + (by ?? 0);
		const from = which === 'from' ? Math.min(Math.max(place, places[0]), handles.to) : handles.from;
		const to =
			which === 'to'
				? Math.max(Math.min(place, places[places.length - 1]), handles.from)
				: handles.to;
		if (from !== handles.from || to !== handles.to) settle(from, to);
	}
	// The years the axis names: its ends, from nine years on also the one in the middle, under
	// its bar (on a shorter axis the ends let one count); a single year once, under its bar.
	const marks = $derived(
		axis.length <= 1
			? axis
			: axis.length > 8
				? [axis[0], axis[Math.floor((axis.length - 1) / 2)], axis[axis.length - 1]]
				: [axis[0], axis[axis.length - 1]]
	);
</script>

<!-- The bar of a year or of "Früher": as high as its share of the choice (alike without
     counts), a line without documents; `inside` the chosen years. -->
{#snippet bar(count: number, inside: boolean)}
	<span
		aria-hidden="true"
		class={[
			'min-h-0.5 w-full max-w-6 rounded-sm',
			inside ? 'bg-primary' : count > 0 ? 'bg-primary/40' : 'bg-border'
		]}
		style:height={showCounts && count > 0
			? `${Math.max(8, Math.round((Math.min(count, most) / most) * 100))}%`
			: count > 0
				? `${WITHOUT_COUNTS * 100}%`
				: '2px'}
	></span>
{/snippet}

<!-- The bar to tap on a desktop, of a year or of "Früher" (in `place`, the year before the
     axis); its name and count as a tooltip ("Help and tooltips"). -->
{#snippet stop(place: number, label: string, pressed: boolean, count: number)}
	{@const before = place === earlier?.to}
	<Tooltip.Root>
		<Tooltip.Trigger>
			{#snippet child({ props })}
				<button
					{...mergeProps(props, {
						onclick: () => (before ? pickEarlier() : pick(place)),
						onkeydown: (event: KeyboardEvent) => step(event, place),
						onfocus: () => (focused = place)
					})}
					type="button"
					data-year={before ? undefined : place}
					data-earlier={before ? '' : undefined}
					data-small-target
					aria-pressed={pressed}
					aria-label={label}
					tabindex={place === tabbable ? 0 : -1}
					class="flex h-full items-end justify-center rounded-sm hover:bg-secondary focus-visible:bg-secondary"
				>
					{@render bar(count, pressed)}
				</button>
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content>{label}</Tooltip.Content>
	</Tooltip.Root>
{/snippet}

<div class="flex flex-col gap-2.5">
	<div class="grid grid-cols-3 gap-1">
		{#each RELATIVE_PERIODS as quick (quick)}
			{@const active = period.period === quick}
			<Chip
				size={phone.current ? 'md' : 'sm'}
				pressed={active}
				class="w-full justify-center px-0.5"
				onclick={() => onchange(active ? NONE : quickPick(quick, serverDay.today()))}
			>
				{QUICK_PICKS[quick]()}
			</Chip>
		{/each}
	</div>
	{#if axis.length > 0}
		<div class="flex flex-col gap-1">
			{#if phone.current}
				<div
					class="grid h-14 items-end justify-items-center gap-0.5"
					style:grid-template-columns={columns}
					aria-hidden="true"
				>
					{#if earlier}
						{@render bar(earlier.count, between(earlier.to))}
						<span></span>
					{/if}
					{#each axis as year (year)}
						{@render bar(counts.get(year) ?? 0, between(year))}
					{/each}
				</div>
				<div bind:this={track} class="relative h-11" role="group" aria-label={m.facet_years()}>
					<span
						aria-hidden="true"
						class="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-border"
					></span>
					<span
						aria-hidden="true"
						class="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-primary"
						style:left={at(handles.from)}
						style:right={`calc(100% - ${at(handles.to)})`}
					></span>
					{#each ['from', 'to'] as const as which (which)}
						<button
							type="button"
							role="slider"
							aria-label={which === 'from' ? m.facet_period_from() : m.facet_period_to()}
							aria-valuemin={places[0]}
							aria-valuemax={places[places.length - 1]}
							aria-valuenow={handles[which]}
							aria-valuetext={handles[which] === earlier?.to ? earlierName : undefined}
							class="absolute top-0 -ml-5.5 grid size-11 touch-none place-items-center"
							style:left={at(handles[which])}
							onpointerdown={(event) => drag(which, event)}
							onkeydown={(event) => nudge(which, event)}
						>
							<span class="size-6 rounded-full border-2 border-primary bg-card" aria-hidden="true"
							></span>
						</button>
					{/each}
				</div>
			{:else}
				<div
					bind:this={bars}
					class="grid h-11 items-end gap-0.5"
					style:grid-template-columns={columns}
					role="group"
					aria-label={m.facet_years()}
				>
					{#if earlier}
						{@render stop(earlier.to, earlierLabel, earlierChosen, earlier.count)}
						<span aria-hidden="true"></span>
					{/if}
					{#each axis as year (year)}
						{@const count = counts.get(year) ?? 0}
						{@render stop(
							year,
							showCounts
								? m.facet_year_count({ year: String(year), count: formatNumber(count) })
								: String(year),
							chosenYear(year),
							count
						)}
					{/each}
				</div>
			{/if}
			<!-- The marks: the word "Früher" under its bar, then the first year at the start of the
			     axis, moved on where the word is wider than that bar and the gap after it; the
			     middle year under its bar, the last at the end; a single year under its bar. -->
			<div
				class="grid gap-0.5 text-xs text-muted-foreground tabular-nums"
				style:grid-template-columns={columns}
				aria-hidden="true"
			>
				{#if earlier || marks.length > 1}
					<div class="col-span-full row-start-1 flex">
						{#if earlier}
							<span class="shrink-0 pr-1.5 whitespace-nowrap" style:min-width={reach}>
								{m.facet_earlier_mark()}
							</span>
						{/if}
						{#if marks.length > 1}<span>{marks[0]}</span>{/if}
					</div>
				{/if}
				{#each marks.length > 1 ? marks.slice(1) : marks as mark (mark)}
					<span
						class={[
							'row-start-1',
							marks.length > 1 && mark === axis[axis.length - 1]
								? 'justify-self-end'
								: 'justify-self-center'
						]}
						style:grid-column={String(axis.indexOf(mark) + (earlier ? 3 : 1))}
					>
						{mark}
					</span>
				{/each}
			</div>
		</div>
		{#if months.length > 0}
			<div
				class="grid h-14 grid-cols-12 items-end gap-0.5 border-t pt-2"
				role="group"
				aria-label={m.facet_months({ year: String(focus) })}
			>
				{#each months as month (month.month)}
					{@const active = chosen?.kind === 'month' && chosen.month === month.month}
					{@const label = showCounts
						? m.facet_month_count({ month: month.name, count: formatNumber(month.count) })
						: month.name}
					<!-- Its name and count as a tooltip, as a year's ("Help and tooltips"); without counts
					     its bar is two fifths high, as a year's. -->
					<Tooltip.Root>
						<Tooltip.Trigger>
							{#snippet child({ props })}
								<button
									{...mergeProps(props, {
										onclick: () =>
											onchange(fixed(active ? yearPeriod(focus ?? 0) : monthPeriod(month.month)))
									})}
									type="button"
									aria-pressed={active}
									aria-label={label}
									data-small-target
									{@attach disabledWhen(month.count === 0 && !active)}
									class="flex h-full flex-col items-center justify-end gap-0.5 text-nano text-muted-foreground disabled:opacity-50 aria-disabled:opacity-50"
								>
									<span
										aria-hidden="true"
										class={[
											'min-h-0.5 w-full max-w-2.5 rounded-sm',
											active ? 'bg-brand' : month.count > 0 ? 'bg-primary/70' : 'bg-border'
										]}
										style:height={showCounts
											? `${Math.round((month.count / monthMost) * MONTH_HEIGHT)}px`
											: month.count > 0
												? `${Math.round(WITHOUT_COUNTS * MONTH_HEIGHT)}px`
												: undefined}
									></span>
									<span class={active ? 'font-semibold text-brand' : ''}>{month.letter}</span>
								</button>
							{/snippet}
						</Tooltip.Trigger>
						<Tooltip.Content>{label}</Tooltip.Content>
					</Tooltip.Root>
				{/each}
			</div>
		{/if}
	{/if}
	{#if showCounts && undated > 0}
		<p class="text-xs text-muted-foreground">
			{m.facet_undated({ count: formatNumber(undated) })}
		</p>
	{/if}
</div>
