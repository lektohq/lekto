<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-system.md`.
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { BarChart } from 'layerchart';
	import { onMount } from 'svelte';
	import VerdictBar, {
		decidedIn,
		VERDICT_KINDS,
		VERDICT_TONES,
		verdictCounts
	} from '#lib/components/VerdictBar.svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import LaneBadge, { LANE_LABELS } from '#lib/components/LaneBadge.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import * as Chart from '#lib/components/ui/chart/index.ts';
	import { formatMs } from '#lib/duration.ts';
	import { describeError } from '#lib/errors.ts';
	import { browserZone, formatNumber, formatPercent, formatList } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { isSignal } from '#lib/signals.ts';
	import { monthLabel } from '#lib/system.ts';
	import { LANE_CHART } from '#lib/tones.ts';
	import { cn } from '#lib/utils.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import ChartTable from '#lib/components/system/ChartTable.svelte';
	import HolderEvaluationCard from '#lib/components/system/HolderEvaluationCard.svelte';
	import { session } from '#lib/session.svelte.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import Chip from '#lib/components/Chip.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Separator } from '#lib/components/ui/separator/index.ts';
	import { type DecidedVia, viaQuery } from '#lib/decided-via.ts';
	import DecidedViaChoice from '#lib/components/system/DecidedViaChoice.svelte';

	// The tab "Automation" of the page "System": how the documents went
	// through their first run, what became of them, how long it took, and how people judged what
	// the automation set at their first decision on a field. For the channels and the period
	// chosen (by default every channel but the migration, 12 months); the numbers are the whole
	// system's and name no document.
	type Report = components['schemas']['AutomationOut'];
	type Channel = components['schemas']['Channel'];
	type Period = components['schemas']['Period'];
	type Lane = components['schemas']['Lane'];
	type Field = components['schemas']['FieldVerdictsOut'];

	const CHANNELS: { value: Channel; label: () => string }[] = [
		{ value: 'web', label: m.automation_channel_web },
		{ value: 'api', label: m.automation_channel_api },
		{ value: 'migration', label: m.automation_channel_migration },
		{ value: 'mail', label: m.automation_channel_mail },
		{ value: 'folder', label: m.automation_channel_folder }
	];
	const PERIODS: { value: Period; label: () => string }[] = [
		{ value: '30d', label: m.automation_period_30d },
		{ value: '12m', label: m.automation_period_12m },
		{ value: 'all', label: m.automation_period_all }
	];
	const LANES = (['green', 'yellow', 'red'] as const).map((lane) => ({
		lane,
		label: LANE_LABELS[lane]
	}));
	const flowFill = (part: Lane | 'running') =>
		part === 'running' ? 'bg-muted-foreground/40' : LANE_CHART[part].fill;
	const SHOWN_CUSTOM = 3;
	const chartConfig = {
		green: { label: LANE_LABELS.green(), color: LANE_CHART.green.color },
		yellow: { label: LANE_LABELS.yellow(), color: LANE_CHART.yellow.color },
		red: { label: LANE_LABELS.red(), color: LANE_CHART.red.color }
	} satisfies Chart.ChartConfig;
	const zone = browserZone();

	// Nothing is chosen until the first report came: it names the API's own choice.
	let channels = $state<Channel[]>([]);
	let period = $state<Period | null>(null);
	let via = $state<DecidedVia>('all');
	let report = $state<Report | null>(null);
	let problem = $state<string | null>(null);
	let openCustom = $state(true);
	let allCustom = $state(false);

	// Switching the channels, the period or the decisions again before the answer came: the
	// newest wins.
	const begin = latest();
	async function load() {
		const current = begin();
		try {
			const found = await unwrap(
				api.GET('/api/v1/automation', {
					params: {
						query: {
							...(period !== null && { channel: [...channels], period }),
							via: viaQuery(via),
							tz: zone
						}
					}
				})
			);
			if (!current()) return;
			report = found;
			problem = null;
			if (period === null) [channels, period] = [found.channels, found.period];
		} catch (failure) {
			if (!current()) return;
			problem = describeError(failure);
		}
	}
	onMount(() => void load());

	function toggle(channel: Channel) {
		if (channels.includes(channel)) {
			if (channels.length === 1) return;
			channels = channels.filter((item) => item !== channel);
		} else {
			channels = CHANNELS.map((item) => item.value).filter(
				(item) => item === channel || channels.includes(item)
			);
		}
		void load();
	}

	function choosePeriod(next: string) {
		period = next as Period;
		void load();
	}

	function chooseVia(next: DecidedVia) {
		via = next;
		void load();
	}

	const percent = (part: number, whole: number) => formatPercent(whole ? part / whole : 0);
	const list = (items: string[]) => formatList(items);

	const total = $derived(report ? report.lanes.green + report.lanes.yellow + report.lanes.red : 0);
	const scope = $derived.by(() => {
		if (!report) return '';
		const channels = list(
			CHANNELS.filter((item) => report?.channels.includes(item.value)).map((item) => item.label())
		);
		const period = PERIODS.find((item) => item.value === report?.period)?.label() ?? '';
		return total === 1
			? m.automation_first_scope_one({ channels, period })
			: m.automation_first_scope({ count: formatNumber(total), channels, period });
	});

	// What became of the documents of each first lane: their lanes now.
	const flows = $derived(
		report
			? LANES.map(({ lane, label }) => {
					const parts = report!.flow.filter((item) => item.first_lane === lane);
					const count = parts.reduce((sum, item) => sum + item.count, 0);
					return {
						lane,
						label,
						count,
						parts: parts.map((item) => ({
							key: (item.lane ?? 'running') as Lane | 'running',
							count: item.count,
							text: flowText(lane, item.lane, item.count)
						}))
					};
				}).filter((item) => item.count > 0)
			: []
	);

	function flowText(first: Lane, now: Lane | null, count: number): string {
		if (now === null) return m.automation_flow_running({ count: formatNumber(count) });
		if (now === first && first !== 'green')
			return m.automation_flow_open({ count: formatNumber(count) });
		if (now === 'green') return m.automation_flow_done({ count: formatNumber(count) });
		if (now === 'yellow') return m.automation_flow_review({ count: formatNumber(count) });
		return m.automation_flow_failed({ count: formatNumber(count) });
	}

	// The months by their first day, labelled with the year once the history spans more than
	// one.
	const months = $derived.by(() => {
		const found = report?.months ?? [];
		const years = new Set(found.map((month) => month.start.slice(0, 4)));
		return found.map((month) => ({
			start: month.start,
			label: monthLabel(month.start, years.size > 1),
			...month.lanes
		}));
	});
	const monthLabels = $derived(new Map(months.map((month) => [month.start, month.label])));
	const labelOf = (start: string) => monthLabels.get(start) ?? start;
	const shares = $derived(
		(report?.months ?? [])
			.map((month) => month.lanes)
			.filter((lanes) => lanes.green + lanes.yellow + lanes.red > 0)
			.map((lanes) => lanes.green / (lanes.green + lanes.yellow + lanes.red))
	);

	const decided = (field: Field) => decidedIn(field.verdicts);
	const hits = (field: Field) => field.verdicts.taken + field.verdicts.accepted;
	const fixed = $derived((report?.fields ?? []).filter((item) => !item.name && decided(item) > 0));
	const custom = $derived((report?.fields ?? []).filter((item) => item.name && decided(item) > 0));
	const customTotal = $derived(
		custom.reduce(
			(sum, item) => ({
				field: 'custom',
				name: null,
				early: 0,
				verdicts: {
					taken: sum.verdicts.taken + item.verdicts.taken,
					accepted: sum.verdicts.accepted + item.verdicts.accepted,
					corrected: sum.verdicts.corrected + item.verdicts.corrected,
					added: sum.verdicts.added + item.verdicts.added
				}
			}),
			{
				field: 'custom',
				name: null,
				early: 0,
				verdicts: { taken: 0, accepted: 0, corrected: 0, added: 0 }
			} as Field
		)
	);
	const early = $derived((report?.fields ?? []).reduce((sum, item) => sum + item.early, 0));

	const longest = $derived(Math.max(1, ...(report?.steps ?? []).map((step) => step.p90_ms ?? 0)));
	const width = (ms: number | null, least: number) =>
		`${Math.max(least, (100 * (ms ?? 0)) / longest).toFixed(1)}%`;
</script>

{#snippet swatch(kind: string, label: string)}
	<span class="inline-flex items-center gap-1.5">
		<span aria-hidden="true" class={cn('size-3 rounded-xs', kind)}></span>{label}
	</span>
{/snippet}

<div class="flex flex-col gap-6">
	{#if period !== null}
		<div class="flex flex-wrap items-center gap-x-7 gap-y-3">
			<div
				role="group"
				aria-label={m.automation_channel()}
				class="flex flex-wrap items-center gap-2"
			>
				<span class="text-meta text-muted-foreground">{m.automation_channel()}</span>
				{#each CHANNELS as item (item.value)}
					{const on = $derived(channels.includes(item.value))}
					<Chip pressed={on} onclick={() => toggle(item.value)}>{item.label()}</Chip>
				{/each}
			</div>
			<div class="flex items-center gap-2">
				<span id="automation-period" class="text-meta text-muted-foreground">
					{m.automation_period()}
				</span>
				<Segmented
					size="sm"
					labelledby="automation-period"
					bind:value={() => period ?? '', choosePeriod}
					options={PERIODS.map((item) => ({ value: item.value, label: item.label() }))}
				/>
			</div>
			<DecidedViaChoice bind:value={() => via, chooseVia} />
		</div>
	{/if}
	<!-- A failed reload: said above what was read before, which stays (web/DESIGN.md, "States"). -->
	<PanelState {problem} loading={!report} onretry={load} />
	{#if report}
		<div class="flex flex-wrap gap-6">
			<Card.Root as="section" size="lg" class="flex min-w-0 flex-[2_1_520px] flex-col gap-4">
				<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
					<SectionTitle
						size="card"
						tip={{ name: m.automation_first_title(), text: m.automation_first_info() }}
					>
						{m.automation_first_title()}
					</SectionTitle>
					<span class="text-meta text-muted-foreground">{scope}</span>
				</div>
				{#if total === 0}
					<EmptyNote size="line">{m.automation_none()}</EmptyNote>
				{:else}
					<div
						role="img"
						aria-label={m.automation_first_bar({
							green: percent(report.lanes.green, total),
							yellow: percent(report.lanes.yellow, total),
							red: percent(report.lanes.red, total)
						})}
						class="flex h-3.5 gap-0.5 overflow-hidden rounded-full"
					>
						{#each LANES as { lane } (lane)}
							<div class={LANE_CHART[lane].fill} style:flex="{report.lanes[lane]} 1 0"></div>
						{/each}
					</div>
					<div class="grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-4">
						{#each LANES as { lane } (lane)}
							<div class="flex flex-col gap-1">
								<LaneBadge {lane} size="md" class="self-start" />
								<span class="text-figure tabular-nums">
									{percent(report.lanes[lane], total)}
								</span>
								<span class="text-meta text-muted-foreground">
									{(
										{
											green: m.automation_first_green,
											yellow: m.automation_first_yellow,
											red: m.automation_first_red
										} as const
									)[lane]({ count: formatNumber(report.lanes[lane]) })}
								</span>
							</div>
						{/each}
					</div>
				{/if}
			</Card.Root>

			<Card.Root as="section" size="lg" class="flex min-w-0 flex-[1_1_260px] flex-col">
				<SectionTitle
					size="card"
					tip={{ name: m.automation_duration_title(), text: m.automation_duration_info() }}
				>
					{m.automation_duration_title()}
				</SectionTitle>
				<div class="mt-4 flex items-baseline gap-2">
					<span class="text-figure tabular-nums">
						{formatMs(report.duration.median_ms)}
					</span>
					<span class="text-meta text-muted-foreground">{m.automation_median()}</span>
				</div>
				<span class="text-meta text-muted-foreground">
					{m.automation_duration_p90({ duration: formatMs(report.duration.p90_ms) })}
				</span>
				<Separator class="my-4" />
				<div class="flex items-baseline gap-2">
					<span class="text-lg font-semibold tabular-nums">{formatMs(report.work.median_ms)}</span>
					<span class="text-meta text-muted-foreground">{m.automation_work()}</span>
				</div>
				<span class="text-meta text-muted-foreground">
					{m.automation_work_p90({ duration: formatMs(report.work.p90_ms) })}
				</span>
			</Card.Root>
		</div>

		{#if flows.length}
			<Card.Root as="section" size="lg">
				<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
					<SectionTitle
						size="card"
						tip={{ name: m.automation_flow_title(), text: m.automation_flow_info() }}
					>
						{m.automation_flow_title()}
					</SectionTitle>
				</div>
				<div class="mt-4 flex flex-col gap-4">
					{#each flows as flow (flow.lane)}
						{const caption = $derived(flow.parts.map((part) => part.text).join(' · '))}
						<div class="grid grid-cols-1 items-start gap-x-5 gap-y-2 sm:grid-cols-[170px_1fr]">
							<div class="flex h-6 items-center gap-2">
								<LaneBadge lane={flow.lane} size="md" />
								<span class="font-semibold tabular-nums">{formatNumber(flow.count)}</span>
								<ArrowRight class="size-4 text-muted-foreground" aria-hidden="true" />
							</div>
							<div class="flex flex-col gap-1.5 pt-2">
								<div
									role="img"
									aria-label={caption}
									class="flex h-2.5 gap-0.5 overflow-hidden rounded-full"
								>
									{#each flow.parts as part (part.key)}
										<div class={flowFill(part.key)} style:flex="{part.count} 1 0"></div>
									{/each}
								</div>
								<span class="text-meta text-muted-foreground">{caption}</span>
							</div>
						</div>
					{/each}
				</div>
			</Card.Root>
		{/if}

		<Card.Root as="section" size="lg">
			<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
				<SectionTitle
					size="card"
					tip={{ name: m.automation_months_title(), text: m.automation_months_info() }}
				>
					{m.automation_months_title()}
				</SectionTitle>
				<span class="text-meta text-muted-foreground">
					{#if shares.length > 1}
						{m.automation_months_share({
							from: percent(shares[0], 1),
							to: percent(shares[shares.length - 1], 1)
						})}
					{:else if report.period === '30d'}
						{m.automation_months_last()}
					{/if}
				</span>
			</div>
			<div class="mt-3 flex flex-wrap gap-4 text-meta text-muted-foreground">
				{#each LANES as { lane, label } (lane)}
					{@render swatch(LANE_CHART[lane].fill, label())}
				{/each}
			</div>
			<div role="img" aria-label={m.automation_months_label()} class="mt-3">
				<Chart.Container config={chartConfig} class="aspect-auto h-[200px] w-full">
					<BarChart
						data={months}
						x="start"
						axis
						grid={{ y: true, x: false }}
						rule={false}
						seriesLayout="stack"
						series={LANES.map(({ lane }) => ({
							key: lane,
							label: chartConfig[lane].label,
							color: chartConfig[lane].color
						}))}
						props={{
							// A line of the card between the lanes.
							bars: { stroke: 'var(--card)', strokeWidth: 1 },
							xAxis: { format: labelOf },
							yAxis: { ticks: 4, format: formatNumber },
							// Without its sum.
							tooltip: { hideTotal: true, header: { format: labelOf } }
						}}
					/>
				</Chart.Container>
			</div>
			<ChartTable
				label={m.automation_months_label()}
				columns={[m.date_part_month(), ...LANES.map(({ label }) => label())]}
				rows={months.map((month) => ({
					key: month.start,
					name: month.label,
					values: LANES.map(({ lane }) => formatNumber(month[lane]))
				}))}
			/>
		</Card.Root>

		<Card.Root as="section" size="lg">
			<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
				<SectionTitle
					size="card"
					tip={{ name: m.automation_hits_title(), text: m.automation_hits_info() }}
				>
					{m.automation_hits_title()}
				</SectionTitle>
			</div>
			<p class="mt-2 max-w-3xl text-meta text-muted-foreground">
				{report.decided === 1
					? m.automation_hits_decided_one()
					: m.automation_hits_decided({ count: formatNumber(report.decided) })}
				{report.untouched === 1
					? m.automation_hits_untouched_one()
					: m.automation_hits_untouched({ count: formatNumber(report.untouched) })}
				{#if early}
					<span>
						{early === 1
							? m.automation_hits_early_one()
							: m.automation_hits_early({ count: formatNumber(early) })}
					</span>
				{/if}
			</p>
			{#if !fixed.length && !custom.length}
				<EmptyNote size="line">{m.automation_hits_none()}</EmptyNote>
			{:else}
				<div class="mt-3.5 flex flex-wrap gap-x-4 gap-y-2 text-meta text-muted-foreground">
					{#each VERDICT_KINDS as { kind, label } (kind)}
						{@render swatch(VERDICT_TONES[kind], label())}
					{/each}
				</div>
				<div
					class="mt-5 grid grid-cols-[repeat(auto-fit,minmax(min(400px,100%),1fr))] gap-x-10 gap-y-5"
				>
					{#each fixed as field (field.field)}
						<div class="flex min-w-0 flex-col gap-1.5">
							<div class="flex items-center justify-between gap-3">
								<span class="font-medium">
									{fieldLabel(field.field, null)}
									<span class="text-xs font-normal text-muted-foreground">
										{decided(field) === 1
											? m.automation_field_decided_one()
											: m.automation_field_decided({ count: formatNumber(decided(field)) })}
									</span>
								</span>
								<span class="font-semibold tabular-nums">
									{percent(hits(field), decided(field))}
									<span class="text-xs font-normal text-muted-foreground">
										{m.automation_field_hit()}
									</span>
								</span>
							</div>
							<VerdictBar verdicts={field.verdicts} class="h-3" />
							<span class="text-xs text-muted-foreground tabular-nums">
								{verdictCounts(field.verdicts)}
							</span>
						</div>
					{/each}
				</div>
				{#if custom.length}
					<div class="mt-5 flex flex-col gap-3.5 border-t pt-4">
						<div class="flex flex-col gap-1.5">
							<div class="flex items-center justify-between gap-3">
								<!-- 24 px to hit with a mouse, 44 px on a phone (web/DESIGN.md, "Touch targets"). -->
								<button
									type="button"
									aria-expanded={openCustom}
									aria-controls={openCustom ? 'automation-custom-fields' : undefined}
									onclick={() => (openCustom = !openCustom)}
									class="relative inline-flex min-h-11 items-center gap-2 text-left font-medium after:absolute after:inset-x-0 after:-inset-y-0.5 sm:min-h-0"
								>
									<ChevronDown
										class={cn(
											'size-4 motion-safe:transition-transform',
											!openCustom && '-rotate-90'
										)}
										aria-hidden="true"
									/>
									{m.automation_custom_fields()}
									<span class="text-xs font-normal text-muted-foreground">
										{decided(customTotal) === 1
											? m.automation_custom_decided_one()
											: custom.length === 1
												? m.automation_custom_decided_one_field({
														count: formatNumber(decided(customTotal))
													})
												: m.automation_custom_decided({
														count: formatNumber(decided(customTotal)),
														fields: formatNumber(custom.length)
													})}
									</span>
								</button>
								<span class="font-semibold tabular-nums">
									{percent(hits(customTotal), decided(customTotal))}
									<span class="text-xs font-normal text-muted-foreground">
										{m.automation_field_hit()}
									</span>
								</span>
							</div>
							<VerdictBar verdicts={customTotal.verdicts} class="h-3" />
						</div>
						{#if openCustom}
							<div
								id="automation-custom-fields"
								class="grid grid-cols-[repeat(auto-fit,minmax(min(280px,100%),1fr))] gap-x-8 gap-y-4 pl-6"
							>
								{#each allCustom ? custom : custom.slice(0, SHOWN_CUSTOM) as field (field.field)}
									<div class="flex min-w-0 flex-col gap-1.5">
										<div class="flex items-center justify-between gap-3 text-meta">
											<span class="min-w-0 truncate">
												{field.name}
												<span class="text-xs text-muted-foreground">
													{formatNumber(decided(field))}
												</span>
											</span>
											<span class="font-semibold tabular-nums">
												{percent(hits(field), decided(field))}
											</span>
										</div>
										<VerdictBar verdicts={field.verdicts} class="h-2" />
									</div>
								{/each}
							</div>
							{#if custom.length > SHOWN_CUSTOM}
								<Button
									variant="link"
									size="inline"
									class="relative self-start pl-6 text-meta font-normal after:absolute after:inset-x-0 after:-inset-y-0.5"
									onclick={() => (allCustom = !allCustom)}
								>
									{#if allCustom}
										{m.automation_custom_fewer()}
									{:else if custom.length - SHOWN_CUSTOM === 1}
										{m.automation_custom_more_one()}
									{:else}
										{m.automation_custom_more({
											count: formatNumber(custom.length - SHOWN_CUSTOM)
										})}
									{/if}
								</Button>
							{/if}
						{/if}
					</div>
				{/if}
			{/if}
		</Card.Root>

		{#if report.steps.length}
			<Card.Root as="section" size="lg">
				<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
					<SectionTitle
						size="card"
						tip={{ name: m.automation_steps_title(), text: m.automation_steps_info() }}
					>
						{m.automation_steps_title()}
					</SectionTitle>
				</div>
				<div class="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-meta text-muted-foreground">
					<span class="inline-flex items-center gap-1.5">
						<span aria-hidden="true" class="h-2 w-4 rounded-full bg-primary"></span>
						{m.automation_median()}
					</span>
					<span class="inline-flex items-center gap-1.5">
						<span aria-hidden="true" class="h-2 w-4 rounded-full bg-chart-5"></span>
						{m.automation_to_p90()}
					</span>
				</div>
				<div class="mt-4 flex flex-col gap-2.5">
					{#each report.steps as step, index (step.node)}
						{const signal = $derived(isSignal(step.node))}
						{#if signal && !isSignal(report.steps[index - 1]?.node)}
							<Eyebrow as="span" class="mt-1.5">{m.automation_steps_signals()}</Eyebrow>
						{/if}
						<div
							class="grid grid-cols-[104px_1fr_96px] items-center gap-3 sm:grid-cols-[170px_1fr_130px]"
						>
							<span class={cn('text-meta', signal && 'border-l-2 pl-3')}>
								{NODE_LABELS[step.node]()}
							</span>
							<div class="relative h-2.5 rounded-full bg-muted">
								<div
									class="absolute inset-y-0 left-0 rounded-full bg-chart-5"
									style:width={width(step.p90_ms, 1.2)}
								></div>
								<div
									class="absolute inset-y-0 left-0 rounded-full bg-primary"
									style:width={width(step.median_ms, 0.8)}
								></div>
							</div>
							<span class="text-right text-meta whitespace-nowrap tabular-nums">
								{formatMs(step.median_ms)}
								<span class="text-muted-foreground">
									{m.automation_step_p90({ duration: formatMs(step.p90_ms) })}
								</span>
							</span>
						</div>
					{/each}
				</div>
			</Card.Root>
		{/if}
	{/if}
	{#if session.isAdmin}<HolderEvaluationCard />{/if}
</div>
