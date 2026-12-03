<script lang="ts">
	import type { components } from '#lib/api/schema.ts';
	import {
		monthPeriod,
		periodOf,
		quickPick,
		RELATIVE_PERIODS,
		yearPeriod,
		type Filters
	} from '#lib/filters.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import Chip from '#lib/components/Chip.svelte';
	import { QUICK_PICKS } from '#lib/period-label.ts';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import { mergeProps } from 'bits-ui';

	type Period = Pick<Filters, 'dateFrom' | 'dateTo' | 'period'>;
	type Year = components['schemas']['YearCount'];

	// The period of the document date (web/DESIGN.md, "Filter bar"): the quick picks in one row,
	// then a bar for every year from the oldest with documents to this one, as high as the
	// documents it holds, so that the whole archive stands in view however many years it spans
	// (Tobi, 01.12.2026). A tap on a bar chooses its year, a tap on another one then the years
	// from the one to the other; a chosen year (or the year of a chosen month) shows its months
	// as bars to choose from; a second tap lets a choice go. On a phone, where a bar is narrower
	// than a finger, two handles under the bars choose the years instead. `showCounts`: not while
	// searching, the counts know no words; the bars then stand alike. A quick pick moves with the
	// day, a year means its year: "Letztes Jahr" and the bar of that year are two choices, though
	// the same days today.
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
		 * chosen, so that its bars stay where they stand (Tobi, 01.12.2026). */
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

	const thisYear = new Date().getFullYear();
	const counts = $derived(new Map(years.map((year) => [year.year, year.count])));
	// Every year from the oldest with documents in the archive (or chosen) to this one.
	const axis = $derived.by(() => {
		const known = [...archive, ...years.map((year) => year.year), ...(range ?? [])];
		if (known.length === 0) return [];
		const first = Math.min(...known);
		const last = Math.max(thisYear, ...known);
		return Array.from({ length: last - first + 1 }, (_, index) => first + index);
	});
	const most = $derived(Math.max(1, ...years.map((year) => year.count)));

	function pick(year: number) {
		if (range && range[0] === range[1]) {
			onchange(year === range[0] ? NONE : span(range[0], year));
			return;
		}
		// Anything else (none, a month, a span, a quick pick): this year alone.
		onchange(fixed(yearPeriod(year)));
	}

	// The bar the keyboard reaches: the first chosen one, else this year's; arrows move along.
	let focused = $state<number | null>(null);
	const tabbable = $derived(focused ?? range?.[0] ?? axis[axis.length - 1]);
	let bars = $state<HTMLElement | null>(null);
	function step(event: KeyboardEvent, year: number) {
		const next = {
			ArrowLeft: year - 1,
			ArrowRight: year + 1,
			Home: axis[0],
			End: axis[axis.length - 1]
		}[event.key];
		if (next === undefined || next < axis[0] || next > axis[axis.length - 1]) return;
		event.preventDefault();
		focused = next;
		bars?.querySelector<HTMLElement>(`[data-year="${next}"]`)?.focus();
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
			const month = `${focus}-${String(index + 1).padStart(2, '0')}`;
			const date = new Date(focus, index, 1);
			return {
				month,
				count: monthCounts.get(month) ?? 0,
				letter: formatDate(date, { month: 'narrow' }),
				name: formatDate(date, { month: 'long', year: 'numeric' })
			};
		});
	});
	const monthMost = $derived(Math.max(1, ...months.map((month) => month.count)));

	// The handles of a phone: the years they stand at while one drags, else the chosen ones,
	// else the ends (every year).
	let dragging = $state<{ from: number; to: number } | null>(null);
	const handles = $derived(
		dragging ?? {
			from: range?.[0] ?? axis[0],
			to: range?.[1] ?? axis[axis.length - 1]
		}
	);
	// A handle stands under the middle of its year's bar.
	const at = (year: number) => ((year - axis[0] + 0.5) / axis.length) * 100;
	let track = $state<HTMLElement | null>(null);
	/** Sets the handles' years; at both ends every year counts, the undated ones too. */
	function settle(from: number, to: number) {
		dragging = null;
		const all = Math.min(from, to) === axis[0] && Math.max(from, to) === axis[axis.length - 1];
		onchange(all ? NONE : span(from, to));
	}
	function yearAt(clientX: number): number {
		const box = track!.getBoundingClientRect();
		const share = (clientX - box.left) / box.width;
		return axis[0] + Math.min(axis.length - 1, Math.max(0, Math.floor(share * axis.length)));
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
			const year = yearAt(moved.clientX);
			if (moving === null) {
				if (year === start.from) return;
				moving = year < start.from ? 'from' : 'to';
			}
			dragging =
				moving === 'from'
					? { from: Math.min(year, start.to), to: start.to }
					: { from: start.from, to: Math.max(year, start.from) };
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
		const edge = { Home: axis[0], End: axis[axis.length - 1] }[event.key];
		if (by === undefined && edge === undefined) return;
		event.preventDefault();
		const year = edge ?? handles[which] + (by ?? 0);
		const from = which === 'from' ? Math.min(Math.max(year, axis[0]), handles.to) : handles.from;
		const to =
			which === 'to' ? Math.max(Math.min(year, axis[axis.length - 1]), handles.from) : handles.to;
		if (from !== handles.from || to !== handles.to) settle(from, to);
	}
	// The years the axis names: its ends, from nine years on also the one in the middle (on a
	// shorter axis the ends let one count, and the middle of an even number of bars stands
	// between two of them); a single year once, under its bar.
	const marks = $derived(
		axis.length <= 1
			? axis
			: axis.length > 8
				? [axis[0], axis[Math.floor((axis.length - 1) / 2)], axis[axis.length - 1]]
				: [axis[0], axis[axis.length - 1]]
	);
</script>

<!-- The bar of a year: as high as its share of the choice (alike without counts), a line
     without documents; `inside` the chosen years. -->
{#snippet bar(year: number, inside: boolean)}
	{@const count = counts.get(year) ?? 0}
	<span
		aria-hidden="true"
		class={[
			'min-h-0.5 w-full max-w-6 rounded-sm',
			inside ? 'bg-primary' : count > 0 ? 'bg-primary/40' : 'bg-border'
		]}
		style:height={showCounts && count > 0
			? `${Math.max(8, Math.round((count / most) * 100))}%`
			: count > 0
				? '40%'
				: '2px'}
	></span>
{/snippet}

<div class="flex flex-col gap-2.5">
	<div class="grid grid-cols-3 gap-1">
		{#each RELATIVE_PERIODS as quick (quick)}
			{@const active = period.period === quick}
			<Chip
				size={phone.current ? 'md' : 'sm'}
				pressed={active}
				class="w-full justify-center px-0.5"
				onclick={() => onchange(active ? NONE : quickPick(quick, new Date()))}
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
					style:grid-template-columns={`repeat(${axis.length}, minmax(0, 1fr))`}
					aria-hidden="true"
				>
					{#each axis as year (year)}
						{@render bar(
							year,
							handles.from <= year && year <= handles.to && (dragging !== null || range !== null)
						)}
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
						style:left={`${at(handles.from)}%`}
						style:right={`${100 - at(handles.to)}%`}
					></span>
					{#each ['from', 'to'] as const as which (which)}
						<button
							type="button"
							role="slider"
							aria-label={which === 'from' ? m.facet_period_from() : m.facet_period_to()}
							aria-valuemin={axis[0]}
							aria-valuemax={axis[axis.length - 1]}
							aria-valuenow={handles[which]}
							class="absolute top-0 -ml-5.5 grid size-11 touch-none place-items-center"
							style:left={`${at(handles[which])}%`}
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
					style:grid-template-columns={`repeat(${axis.length}, minmax(0, 1fr))`}
					role="group"
					aria-label={m.facet_years()}
				>
					{#each axis as year (year)}
						{@const count = counts.get(year) ?? 0}
						{@const label = showCounts
							? m.facet_year_count({ year: String(year), count: formatNumber(count) })
							: String(year)}
						<!-- The year and its count as a tooltip ("Help and tooltips": no title on a
						     button). -->
						<Tooltip.Root>
							<Tooltip.Trigger>
								{#snippet child({ props })}
									<button
										{...mergeProps(props, {
											onclick: () => pick(year),
											onkeydown: (event: KeyboardEvent) => step(event, year),
											onfocus: () => (focused = year)
										})}
										type="button"
										data-year={year}
										data-small-target
										aria-pressed={chosenYear(year)}
										aria-label={label}
										tabindex={year === tabbable ? 0 : -1}
										class="flex h-full items-end justify-center rounded-sm hover:bg-secondary focus-visible:bg-secondary"
									>
										{@render bar(year, chosenYear(year))}
									</button>
								{/snippet}
							</Tooltip.Trigger>
							<Tooltip.Content>{label}</Tooltip.Content>
						</Tooltip.Root>
					{/each}
				</div>
			{/if}
			<div
				class={[
					'flex text-xs text-muted-foreground tabular-nums',
					marks.length > 1 ? 'justify-between' : 'justify-center'
				]}
				aria-hidden="true"
			>
				{#each marks as mark (mark)}<span>{mark}</span>{/each}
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
					<button
						type="button"
						aria-pressed={active}
						aria-label={m.facet_month_count({
							month: month.name,
							count: formatNumber(month.count)
						})}
						title={m.facet_month_count({ month: month.name, count: formatNumber(month.count) })}
						data-small-target
						disabled={month.count === 0 && !active}
						class="flex h-full flex-col items-center justify-end gap-0.5 text-nano text-muted-foreground disabled:opacity-50"
						onclick={() =>
							onchange(fixed(active ? yearPeriod(focus ?? 0) : monthPeriod(month.month)))}
					>
						<span
							aria-hidden="true"
							class={[
								'min-h-0.5 w-full max-w-2.5 rounded-sm',
								active ? 'bg-brand' : month.count > 0 ? 'bg-primary/70' : 'bg-border'
							]}
							style:height={`${Math.round((month.count / monthMost) * 32)}px`}
						></span>
						<span class={active ? 'font-semibold text-brand' : ''}>{month.letter}</span>
					</button>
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
