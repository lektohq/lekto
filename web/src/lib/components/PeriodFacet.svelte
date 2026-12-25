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
	// and those beyond the last twenty, stand in one bar "Früher" before the others, those after
	// such a gap behind this year in one bar "Später" after them, both no higher than the highest
	// year. A tap on a bar chooses its year (on "Früher" and "Später" their years), a tap on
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
	/** Years without documents between two years with documents from which the years beyond them
	 * stand in one bar: "Früher" before the axis, "Später" behind this year. */
	const GAP = 5;
	/** The most years that stand as bars of their own; older ones go to "Früher" too, gap or
	 * none. */
	const MOST_YEARS = 20;
	/** The years with documents, of the archive and of the choice, from the oldest. */
	const known = $derived(
		[...new Set([...archive, ...years.map((year) => year.year)])].sort((one, other) => one - other)
	);
	/** The years `from` to `to` in one bar: the documents of the choice in them, its name
	 * ("Früher, 1950 bis 2009") and, as a year names its bar, its label with the count. */
	function gathered(
		from: number,
		to: number,
		named: typeof m.facet_earlier,
		counted: typeof m.facet_earlier_count
	) {
		const count = years
			.filter((year) => from <= year.year && year.year <= to)
			.reduce((sum, year) => sum + year.count, 0);
		const ends = { from: String(from), to: String(to) };
		const name = named(ends);
		const label = showCounts ? counted({ ...ends, count: formatNumber(count) }) : name;
		return { from, to, count, name, label };
	}
	// Where the axis ends: this year, or a later one with documents that no such gap parts from the
	// one before it. This year always keeps its place among the `MOST_YEARS`.
	const last = $derived(
		known.reduce(
			(end, year) => (year > end && year - end <= GAP && year - thisYear < MOST_YEARS ? year : end),
			thisYear
		)
	);
	// The bar "Später": the years from the one after the axis to the newest with documents (or
	// chosen); null where none lies beyond the axis.
	const later = $derived.by(() => {
		const newest = Math.max(...known, ...(range ?? []));
		if (newest <= last) return null;
		return gathered(last + 1, newest, m.facet_later, m.facet_later_count);
	});
	// The bar "Früher": the years of the archive before the last such gap up to this year or
	// before the last `MOST_YEARS`, whichever reaches further, from the oldest to the year before
	// the axis; null where neither leaves a year of the archive.
	const earlier = $derived.by(() => {
		if (known.length === 0) return null;
		const after = known.findLastIndex(
			(year, index) => index > 0 && year <= thisYear && year - known[index - 1] > GAP
		);
		const to = Math.max(after < 0 ? -Infinity : known[after] - 1, last - MOST_YEARS);
		if (to < known[0]) return null;
		return gathered(known[0], to, m.facet_earlier, m.facet_earlier_count);
	});
	// Every year from the oldest with documents in the archive (or chosen) to the last; with
	// "Früher", from the year after its years.
	const axis = $derived.by(() => {
		if (known.length === 0 && range === null) return [];
		const first = earlier ? earlier.to + 1 : Math.min(thisYear, ...known, ...(range ?? []));
		return Array.from({ length: last - first + 1 }, (_, index) => first + index);
	});
	// The places of the bars, for the keyboard and the handles: "Früher" in the place of its last
	// year, the one before the axis, then the years of the axis, "Später" in the place of its
	// first year, the one after it.
	const places = $derived([
		...(earlier ? [earlier.to] : []),
		...axis,
		...(later ? [later.from] : [])
	]);
	/** The place of a year: its own on the axis, "Früher" for one before it, "Später" for one
	 * after it. */
	const placeOf = (year: number) =>
		earlier && year <= earlier.to ? earlier.to : later && year >= later.from ? later.from : year;
	/** "Früher" or "Später" at its place; null at a year of the axis. */
	const beyondAt = (place: number) =>
		place === earlier?.to ? earlier : place === later?.from ? later : null;
	// The scale of the bars: the most documents of a year on the axis. "Früher" and "Später" set
	// none and stand no higher than that.
	const most = $derived(
		Math.max(1, ...years.filter((year) => axis.includes(year.year)).map((year) => year.count))
	);
	// "Früher" and "Später" stand chosen while the chosen years reach into their years, also those
	// of an old address that lie beyond the axis; their own years exactly let go on a tap.
	const earlierChosen = $derived(earlier !== null && range !== null && range[0] <= earlier.to);
	const laterChosen = $derived(later !== null && range !== null && range[1] >= later.from);
	/** The height of the bar of the month with the most documents, in pixels. */
	const MONTH_HEIGHT = 32;
	/** The height of a bar with documents while the counts are hidden, as a share of the
	 * highest. */
	const WITHOUT_COUNTS = 0.4;
	// The columns of the bars and the marks: "Früher" and a gap of its own, a column for each year
	// of the axis, then a gap and "Später".
	const APART = 6;
	const columns = $derived(
		`${earlier ? `minmax(0, 1fr) ${APART}px ` : ''}repeat(${axis.length}, minmax(0, 1fr))` +
			(later ? ` ${APART}px minmax(0, 1fr)` : '')
	);

	function pick(year: number) {
		if (range && range[0] === range[1] && !earlierChosen && !laterChosen) {
			onchange(year === range[0] ? NONE : span(range[0], year));
			return;
		}
		// Anything else (none, a month, a span, a quick pick, "Früher", "Später"): this year alone.
		onchange(fixed(yearPeriod(year)));
	}
	/** "Früher" and "Später": their years, from the oldest of the archive to the one before the
	 * axis, from the one after it to the newest; a second tap lets them go. */
	function pickAll({ from, to }: { from: number; to: number }) {
		const exact = range !== null && range[0] === from && range[1] === to;
		onchange(exact ? NONE : span(from, to));
	}

	// The bar the keyboard reaches: the first chosen one, else this year's; arrows move along,
	// from "Früher" to "Später".
	let focused = $state<number | null>(null);
	const tabbable = $derived(
		focused !== null && places.includes(focused) ? focused : range ? placeOf(range[0]) : thisYear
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
				next === earlier?.to
					? '[data-earlier]'
					: next === later?.from
						? '[data-later]'
						: `[data-year="${next}"]`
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
	// The gaps after "Früher" and before "Später" on the track: a column of its own and one more
	// gap between columns (`gap-0.5`).
	const lead = $derived(earlier ? APART + 2 : 0);
	const trail = $derived(later ? APART + 2 : 0);
	/** Where the axis begins and ends, from the edge beside it: the column of "Früher" or
	 * "Später", its gap and the gaps between the columns (`gap-0.5`). */
	const reach = (gap: number) => `calc((100% - ${lead + trail}px) / ${places.length} + ${gap}px)`;
	// A handle stands under the middle of its place's bar.
	function at(place: number) {
		const index = place - places[0];
		const share = (index + 0.5) / places.length;
		const gaps = (index > 0 ? lead : 0) + (place === later?.from ? trail : 0);
		return `calc((100% - ${lead + trail}px) * ${share} + ${gaps}px)`;
	}
	let track = $state<HTMLElement | null>(null);
	/** Sets the years of the handles' places; at both ends every year counts, the undated ones
	 * too. On "Früher" the start means the oldest year of the archive, the end the year before the
	 * axis; on "Später" the start the year after the axis, the end the newest one. A handle that
	 * stays where the chosen years put it keeps their year. */
	function settle(from: number, to: number) {
		dragging = null;
		const all =
			Math.min(from, to) === places[0] && Math.max(from, to) === places[places.length - 1];
		const first =
			range && from === placeOf(range[0]) ? range[0] : from === earlier?.to ? earlier.from : from;
		const final = range && to === placeOf(range[1]) ? range[1] : to === later?.from ? later.to : to;
		onchange(all ? NONE : span(first, final));
	}
	function placeAt(clientX: number): number {
		const box = track!.getBoundingClientRect();
		const x = clientX - box.left;
		const width = (box.width - lead - trail) / places.length;
		// "Früher" and "Später" reach to the middle of the gap beside them.
		if (earlier && x < width + lead / 2) return earlier.to;
		if (later && x > box.width - width - trail / 2) return later.from;
		const index = Math.floor((x - lead) / width) - (earlier ? 1 : 0);
		return axis[Math.min(axis.length - 1, Math.max(0, index))];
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

<!-- The bar of a year, of "Früher" or of "Später": as high as its share of the choice (alike
     without counts), a line without documents; `inside` the chosen years. -->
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

<!-- The bar to tap on a desktop, of a year, of "Früher" or of "Später" (in `place`, the year
     before or after the axis); its name and count as a tooltip ("Help and tooltips"). -->
{#snippet stop(place: number, label: string, pressed: boolean, count: number)}
	{@const beyond = beyondAt(place)}
	<Tooltip.Root>
		<Tooltip.Trigger>
			{#snippet child({ props })}
				<button
					{...mergeProps(props, {
						onclick: () => (beyond ? pickAll(beyond) : pick(place)),
						onkeydown: (event: KeyboardEvent) => step(event, place),
						onfocus: () => (focused = place)
					})}
					type="button"
					data-year={beyond ? undefined : place}
					data-earlier={beyond && beyond === earlier ? '' : undefined}
					data-later={beyond && beyond === later ? '' : undefined}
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
					{#if later}
						<span></span>
						{@render bar(later.count, between(later.from))}
					{/if}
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
							aria-valuetext={beyondAt(handles[which])?.name}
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
						{@render stop(earlier.to, earlier.label, earlierChosen, earlier.count)}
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
					{#if later}
						<span aria-hidden="true"></span>
						{@render stop(later.from, later.label, laterChosen, later.count)}
					{/if}
				</div>
			{/if}
			<!-- The marks: the word "Früher" under its bar, then the first year at the start of the
			     axis; the last year at its end, then the word "Später" under its bar. A word wider
			     than its bar and the gap beside it moves the year on. The middle year under its bar;
			     a single year under its bar. -->
			<div
				class="grid gap-0.5 text-xs text-muted-foreground tabular-nums"
				style:grid-template-columns={columns}
				aria-hidden="true"
			>
				{#if earlier || marks.length > 1}
					<div class="col-span-full row-start-1 flex">
						{#if earlier}
							<span class="shrink-0 pr-1.5 whitespace-nowrap" style:min-width={reach(lead)}>
								{m.facet_earlier_mark()}
							</span>
						{/if}
						{#if marks.length > 1}<span>{marks[0]}</span>{/if}
					</div>
				{/if}
				{#if later || marks.length > 1}
					<div class="col-span-full row-start-1 flex justify-end">
						{#if marks.length > 1}<span>{marks[marks.length - 1]}</span>{/if}
						{#if later}
							<span
								class="shrink-0 pl-1.5 text-right whitespace-nowrap"
								style:min-width={reach(trail)}
							>
								{m.facet_later_mark()}
							</span>
						{/if}
					</div>
				{/if}
				{#each marks.length > 1 ? marks.slice(1, -1) : marks as mark (mark)}
					<span
						class="row-start-1 justify-self-center"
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
