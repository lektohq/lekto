<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-system.md`.
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { LineChart, Spline } from 'layerchart';
	import { onMount, untrack } from 'svelte';
	import { type CheckField } from '#lib/check-fields.ts';
	import { Progress } from '#lib/components/ui/progress/index.ts';
	import { latest } from '#lib/latest.ts';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import Meter from '#lib/components/Meter.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import StatTile from '#lib/components/StatTile.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import * as Chart from '#lib/components/ui/chart/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { browserZone, formatDate, formatMoment, formatNumber, formatPercent } from '#lib/i18n.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { SIGNAL_NODES } from '#lib/signals.ts';
	import { cn } from '#lib/utils.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Separator } from '#lib/components/ui/separator/index.ts';
	import { type DecidedVia, viaQuery } from '#lib/decided-via.ts';
	import ChartTable from '#lib/components/system/ChartTable.svelte';
	import DecidedViaChoice from '#lib/components/system/DecidedViaChoice.svelte';

	// The tab "Classifier" of the page "System": what the latest model
	// learned and how well, how far the next training is, how the models got better, and how
	// often each signal named the value a person decided (web and API, 12 months). Every user
	// sees it; training on request is for who manages the system (it also trains on its own).
	type Status = components['schemas']['ClassifierStatusOut'];
	type Model = components['schemas']['ClassifierModelOut'];
	type Signals = components['schemas']['SignalsOut'];
	type Node = components['schemas']['Node'];

	const FIELDS: readonly CheckField[] = [
		'contact',
		'document_type',
		'topic',
		'space',
		'document_date'
	];
	const chartConfig = {
		contact: { label: m.field_contact(), color: 'var(--primary)' },
		document_type: { label: m.field_document_type(), color: 'var(--chart-4)' }
	} satisfies Chart.ChartConfig;
	const zone = browserZone();

	let status = $state<Status | null>(null);
	let models = $state<Model[]>([]);
	let signals = $state<Signals | null>(null);
	// Which decisions the hit rates count: all, in Lekto itself or over an API token.
	let via = $state<DecidedVia>('all');
	let unavailable = $state(false);
	let problem = $state<string | null>(null);
	let signalsProblem = $state<string | null>(null);
	let busy = $state(false);

	// Loaded again after a break of the stream and after a training: the newest answer wins.
	const begin = latest();
	async function load() {
		const current = begin();
		try {
			const found = await Promise.all([
				unwrap(api.GET('/api/v1/classifier')),
				unwrap(api.GET('/api/v1/classifier/models'))
			]);
			if (!current()) return;
			[status, models] = found;
			problem = null;
			unavailable = false;
		} catch (failure) {
			if (!current()) return;
			const code = failure instanceof ApiError ? failure.problem?.reason?.code : undefined;
			if (code === 'classifier_not_configured') unavailable = true;
			else problem = describeError(failure);
		}
	}

	// The hit rates on their own, read by a load and by a choice alike, under one guard: the
	// newest asked wins, so a load asked before a choice cannot answer over it. `shown`: what
	// they count.
	const beginSignals = latest();
	let shown: DecidedVia = 'all';
	/** Reads the hit rates of `chosen` into `signals`, unless a later read overtook it. Where
	 * the newest fails, the choice goes back to the one the rates shown count, and the words for
	 * the failure come back. */
	async function readSignals(chosen: DecidedVia): Promise<string | null> {
		const current = beginSignals();
		try {
			const found = await unwrap(
				api.GET('/api/v1/automation/signals', {
					params: { query: { via: viaQuery(chosen), tz: zone } }
				})
			);
			if (current()) [signals, shown, signalsProblem] = [found, chosen, null];
			return null;
		} catch (failure) {
			if (!current()) return null;
			via = shown;
			return describeError(failure);
		}
	}

	async function loadSignals() {
		signalsProblem = (await readSignals(via)) ?? signalsProblem;
	}

	// Another choice of decisions: the hit rates alone again.
	async function choose(next: DecidedVia) {
		via = next;
		const failed = await readSignals(next);
		if (!failed) return;
		if (signals) toast.error(failed);
		else signalsProblem = failed;
	}

	// Again after a break of the stream.
	$effect(() => {
		void events.generation;
		untrack(() => {
			void load();
			void loadSignals();
		});
	});

	// A training runs in the background: its model shows once it is stored.
	onMount(() =>
		events.on('classifier.trained', (event) => {
			toast.success(m.classifier_trained({ number: String(event.number) }));
			void load();
			void loadSignals();
		})
	);

	async function train() {
		if (busy) return;
		busy = true;
		try {
			await unwrap(api.POST('/api/v1/classifier/train'));
			toast.success(m.classifier_train_queued());
		} catch (failure) {
			toast.error(describeError(failure));
		} finally {
			busy = false;
		}
	}

	const percent = (value: number | null | undefined) =>
		value == null ? '–' : formatPercent(value);

	const measured = $derived(
		models
			.filter((model) => model.accuracy?.contact != null || model.accuracy?.document_type != null)
			.map((model) => ({
				number: model.number,
				examples: model.examples,
				contact: model.accuracy?.contact ?? null,
				document_type: model.accuracy?.document_type ?? null
			}))
	);
	const latestMeasured = $derived(measured.at(-1));
	// The axis from a tenth below the weakest measurement; at most eight models named on it.
	const floor = $derived(
		Math.max(
			0,
			Math.floor(
				Math.min(
					1,
					...measured.flatMap((model) => [model.contact ?? 1, model.document_type ?? 1])
				) * 10
			) /
				10 -
				0.1
		)
	);
	const ticks = $derived(
		measured
			.filter(
				(_, index) => index % Math.ceil(measured.length / 8) === 0 || index === measured.length - 1
			)
			.map((model) => model.number)
	);
	const tickLabel = (number: number) => {
		const model = measured.find((item) => item.number === number);
		return model
			? `${m.classifier_history_model({ number })}\n${m.classifier_history_examples({ count: formatNumber(model.examples) })}`
			: m.classifier_history_model({ number });
	};
	// Towards the next training, or the first model.
	const done = $derived(status ? (status.model ? status.since : status.confirmed) : 0);
	const needed = $derived(status ? (status.model ? status.retrain_after : status.min_examples) : 1);

	// Per signal and field: the share of its hits among the decisions it named a value in, and
	// the best signal of each field.
	const table = $derived.by(() => {
		const found = new Map(
			(signals?.signals ?? []).map((item) => [`${item.signal} ${item.field}`, item])
		);
		const rate = (signal: Node, field: string) => {
			const item = found.get(`${signal} ${field}`);
			const named = item ? item.hits + item.misses : 0;
			return item && named ? { share: item.hits / named, named, decided: item.decided } : null;
		};
		const best = Object.fromEntries(
			FIELDS.map((field) => {
				const shares = SIGNAL_NODES.map((signal) => rate(signal, field)?.share ?? -1);
				const top = Math.max(...shares);
				return [field, top >= 0 ? SIGNAL_NODES[shares.indexOf(top)] : null];
			})
		);
		return SIGNAL_NODES.map((signal) => ({
			signal,
			cells: FIELDS.map((field) => ({
				field,
				rate: rate(signal, field),
				best: best[field] === signal
			}))
		}));
	});
	const anySignal = $derived((signals?.signals ?? []).some((item) => item.hits + item.misses > 0));
</script>

<div class="flex flex-col gap-6">
	<!-- A failed reload: said above what was read before, which stays (web/DESIGN.md, "States"). -->
	{#if !unavailable}
		<PanelState {problem} loading={!status} onretry={load} />
	{/if}
	{#if unavailable}
		<p class="text-muted-foreground">{m.classifier_not_configured()}</p>
	{:else if status}
		<div class="flex flex-wrap gap-6">
			<Card.Root as="section" size="lg" class="flex min-w-0 flex-[2_1_560px] flex-col gap-[18px]">
				<div class="flex flex-wrap items-start justify-between gap-3">
					<div class="flex flex-col gap-0.5">
						{#if status.model}
							{@const model = status.model}
							<SectionTitle
								size="card"
								tip={{
									name: m.classifier_model_title({ number: model.number }),
									text: m.classifier_model_info()
								}}
							>
								{m.classifier_model_title({ number: model.number })}
							</SectionTitle>
							<span class="text-meta text-muted-foreground">
								{model.examples_until
									? m.classifier_model_trained_until({
											date: formatMoment(model.trained_at),
											examples: formatNumber(model.examples),
											until: formatDate(model.examples_until, {
												day: 'numeric',
												month: 'numeric',
												hour: '2-digit',
												minute: '2-digit'
											})
										})
									: m.classifier_model_trained({
											date: formatMoment(model.trained_at),
											examples: formatNumber(model.examples)
										})}
							</span>
						{:else}
							<SectionTitle
								size="card"
								tip={{ name: m.classifier_no_model(), text: m.classifier_model_info() }}
							>
								{m.classifier_no_model()}
							</SectionTitle>
						{/if}
					</div>
					{#if session.may('manage:system')}
						<Button onclick={train} {busy}>
							<RefreshCw aria-hidden="true" />{m.classifier_train()}
						</Button>
					{/if}
				</div>
				{#if status.model}
					{@const model = status.model}
					<div class="grid grid-cols-[repeat(auto-fit,minmax(120px,1fr))] gap-3">
						{#each [[model.classes.contact, m.classifier_class_contacts()], [model.classes.document_type, m.classifier_class_types()], [model.classes.topic, m.classifier_class_topics()], [model.classes.tags, m.classifier_class_tags()], [model.classes.space, m.classifier_class_spaces()], [model.learned_identifiers, m.classifier_class_identifiers()]] as const as [count, label] (label)}
							<StatTile value={formatNumber(count)} {label} tone="quiet" />
						{/each}
					</div>
					{#if model.accuracy}
						{@const accuracy = model.accuracy}
						<div class="flex flex-col gap-2.5">
							<span class="text-meta text-muted-foreground">
								{m.classifier_tested({ tested: formatNumber(accuracy.tested) })}
							</span>
							{#each [[m.field_contact(), accuracy.contact], [m.field_document_type(), accuracy.document_type]] as const as [label, value] (label)}
								<div class="grid grid-cols-[120px_1fr_48px] items-center gap-3">
									<span class="text-meta">{label}</span>
									<Meter value={value ?? 0} {label} />
									<span class="text-right font-semibold tabular-nums">{percent(value)}</span>
								</div>
							{/each}
						</div>
					{:else}
						<span class="text-meta text-muted-foreground">
							{m.classifier_accuracy_none()}
						</span>
					{/if}
					{#if model.method}
						<span class="font-mono text-xs text-muted-foreground">{model.method}</span>
					{/if}
				{/if}
			</Card.Root>

			<Card.Root as="section" size="lg" class="flex min-w-0 flex-[1_1_280px] flex-col gap-3">
				<SectionTitle
					size="card"
					tip={{ name: m.classifier_next_title(), text: m.classifier_next_info() }}
				>
					{m.classifier_next_title()}
				</SectionTitle>
				<div class="flex items-baseline gap-2">
					<span class="text-figure tabular-nums">
						{formatNumber(done)}
					</span>
					<span class="text-muted-foreground">
						{m.classifier_next_of({ needed: formatNumber(needed) })}
					</span>
				</div>
				<Progress
					value={Math.min(done, needed)}
					max={Math.max(1, needed)}
					aria-label={m.classifier_next_label()}
					class="h-2.5"
				/>
				<span class="text-meta text-muted-foreground">
					{status.model
						? m.classifier_next_text({ number: status.model.number })
						: m.classifier_first_text()}
				</span>
				<Separator class="my-1" />
				<span class="text-meta text-muted-foreground">
					{status.confirmed === 1
						? m.classifier_confirmed_total_one()
						: m.classifier_confirmed_total({ count: formatNumber(status.confirmed) })}
				</span>
				<div class="flex flex-col gap-0.5 text-meta text-muted-foreground">
					<span>{m.classifier_thresholds()}</span>
					<ul>
						{#each [[m.field_contact(), status.thresholds.contact], [m.field_document_type(), status.thresholds.document_type], [m.field_topic(), status.thresholds.topic], [m.field_space(), status.thresholds.space], [m.field_tags(), status.thresholds.tags]] as const as [field, threshold] (field)}
							<li>{m.classifier_threshold({ field, threshold: percent(threshold) })}</li>
						{/each}
					</ul>
				</div>
			</Card.Root>
		</div>

		<Card.Root as="section" size="lg">
			<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
				<SectionTitle
					size="card"
					tip={{ name: m.classifier_history_title(), text: m.classifier_history_info() }}
				>
					{m.classifier_history_title()}
				</SectionTitle>
			</div>
			{#if measured.length < 2}
				<EmptyNote size="line">{m.classifier_history_none()}</EmptyNote>
			{:else}
				<div class="mt-3 flex flex-wrap gap-x-[18px] gap-y-2 text-meta text-muted-foreground">
					<span class="inline-flex items-center gap-1.5">
						<span aria-hidden="true" class="w-[18px] border-t-[2.5px] border-primary"></span>
						{m.field_contact()}
						{#if latestMeasured}
							<span class="font-semibold text-brand">{percent(latestMeasured.contact)}</span>
						{/if}
					</span>
					<span class="inline-flex items-center gap-1.5">
						<span aria-hidden="true" class="w-[18px] border-t-[2.5px] border-dashed border-chart-4"
						></span>
						{m.field_document_type()}
						{#if latestMeasured}
							<span class="font-semibold text-chart-4">
								{percent(latestMeasured.document_type)}
							</span>
						{/if}
					</span>
				</div>
				<div role="img" aria-label={m.classifier_history_label()} class="mt-3">
					<Chart.Container config={chartConfig} class="aspect-auto h-[220px] w-full">
						<LineChart
							data={measured}
							x="number"
							axis
							yDomain={[floor, 1]}
							padding={{ top: 8, left: 48, right: 56, bottom: 40 }}
							points={{ r: 4 }}
							series={[
								{
									key: 'contact',
									label: chartConfig.contact.label,
									color: chartConfig.contact.color
								},
								{
									key: 'document_type',
									label: chartConfig.document_type.label,
									color: chartConfig.document_type.color
								}
							]}
							props={{
								xAxis: {
									ticks: ticks,
									format: (value: number) => tickLabel(value),
									tickMultiline: true,
									tickOcclusion: { priority: 'start-end', padding: 8 }
								},
								// The floor has no label.
								yAxis: {
									ticks: 4,
									format: (value: number) => (value === floor ? '' : percent(value))
								}
							}}
						>
							{#snippet marks({ context })}
								{#each context.series.visibleSeries as line (line.key)}
									<Spline
										seriesKey={line.key}
										strokeWidth={2.2}
										stroke-dasharray={line.key === 'document_type' ? '6 4' : undefined}
									/>
								{/each}
							{/snippet}
						</LineChart>
					</Chart.Container>
				</div>
				<ChartTable
					label={m.classifier_history_label()}
					columns={[
						m.classifier_history_col_model(),
						m.classifier_history_col_examples(),
						m.field_contact(),
						m.field_document_type()
					]}
					rows={measured.map((model) => ({
						key: model.number,
						name: m.classifier_history_model({ number: model.number }),
						values: [
							formatNumber(model.examples),
							percent(model.contact),
							percent(model.document_type)
						]
					}))}
				/>
			{/if}
		</Card.Root>

		<Card.Root as="section" size="lg">
			<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
				<SectionTitle
					size="card"
					tip={{ name: m.classifier_signals_title(), text: m.classifier_signals_info() }}
				>
					{m.classifier_signals_title()}
				</SectionTitle>
			</div>
			<DecidedViaChoice class="mt-3" bind:value={() => via, (next) => void choose(next)} />
			<div class="mt-4 flex flex-col gap-4">
				<PanelState
					problem={signalsProblem}
					loading={!signals}
					empty={anySignal ? null : m.classifier_signals_none()}
					size="line"
					onretry={loadSignals}
				/>
				{#if anySignal}
					<Table.Root
						label={m.classifier_signals_title()}
						class="w-full min-w-[720px] border-collapse tabular-nums"
					>
						<Table.Header>
							<Table.Row>
								<Table.Head
									scope="col"
									class="border-b pr-3 pb-2.5 text-left text-xs font-medium text-muted-foreground"
								>
									{m.classifier_signal()}
								</Table.Head>
								{#each FIELDS as field (field)}
									<Table.Head
										scope="col"
										class="border-b px-3 pb-2.5 text-left text-xs font-medium text-muted-foreground"
									>
										{fieldLabel(field, null)}
									</Table.Head>
								{/each}
							</Table.Row>
						</Table.Header>
						<Table.Body>
							{#each table as row (row.signal)}
								<Table.Row>
									<Table.Head
										scope="row"
										class="border-b py-3.5 pr-3 text-left font-medium whitespace-nowrap"
									>
										{NODE_LABELS[row.signal]()}
									</Table.Head>
									{#each row.cells as cell (cell.field)}
										<Table.Cell class="border-b px-3 py-3.5 align-top">
											{#if cell.rate}
												<div class="flex min-w-[110px] flex-col gap-[5px]">
													<span class={cn('text-lg font-semibold', cell.best && 'text-brand')}>
														{percent(cell.rate.share)}
														{#if cell.best}
															<Badge variant="primary" class="ml-1.5 align-middle">
																{m.classifier_signal_best()}
															</Badge>
														{/if}
													</span>
													<Meter value={cell.rate.share} size="sm" />
													<span class="text-xs text-muted-foreground">
														{m.classifier_signal_of({
															count: formatNumber(cell.rate.named),
															decided: formatNumber(cell.rate.decided)
														})}
													</span>
												</div>
											{:else}
												<span class="text-muted-foreground" aria-hidden="true">–</span>
												<span class="sr-only">{m.classifier_signal_none()}</span>
											{/if}
										</Table.Cell>
									{/each}
								</Table.Row>
							{/each}
						</Table.Body>
					</Table.Root>
				{/if}
			</div>
		</Card.Root>
	{/if}
</div>
