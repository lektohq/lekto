<script lang="ts">
	import RotateCw from '@lucide/svelte/icons/rotate-cw';
	import Wrench from '@lucide/svelte/icons/wrench';
	import { onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import PanelState from '#lib/components/PanelState.svelte';
	import StatTile from '#lib/components/StatTile.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { formatDuration, formatMs } from '#lib/duration.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import {
		jobDue,
		jobRun,
		jobWait,
		kindLabel,
		OPEN_STATES,
		STATE_LABELS,
		totals,
		workersStill,
		type Job,
		type JobKind,
		type JobState,
		type JobsSummary,
		secondsBetween
	} from '#lib/jobs.ts';
	import { loader } from '#lib/loader.svelte.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { rememberedPageSize } from '#lib/page-size.ts';
	import { Pager } from '#lib/paging.svelte.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import { TONE_HALO, TONE_TEXT, type Tone } from '#lib/tones.ts';
	import Loading from '#lib/components/Loading.svelte';
	import MaintenanceDialog from '#lib/components/system/MaintenanceDialog.svelte';
	import { session } from '#lib/session.svelte.ts';
	import { pollWhileVisible } from '#lib/visible.ts';

	// The tab "Jobs" of the page "System": whether a worker takes jobs, how many stand where,
	// and the jobs as a table, the open ones in the order the workers take them (what runs next
	// on top), the failed ones (who manages the system tries them again) and the done ones with how long each
	// waited and ran, by state and kind; below the done ones, how long each kind takes. Beside the
	// kinds who manages the system opens the maintenance. It asks again every five seconds while the page is in
	// view, the durations every minute; no events.
	type View = 'open' | 'failed' | 'done';
	type Durations = components['schemas']['JobDurationsOut'];

	const POLL = 5_000;
	const SLOW_POLL = 60_000;
	const STATES: Record<View, readonly JobState[]> = {
		open: OPEN_STATES,
		failed: ['failed'],
		done: ['done']
	};

	let view = $state<View>('open');
	let kind = $state<JobKind | ''>('');
	let summary = $state<JobsSummary | null>(null);
	let durations = $state<Durations | null>(null);
	let busy = $state<string | null>(null);
	let maintaining = $state(false);

	const jobs = new Pager<Job>(async (offset, limit) => {
		const found = await unwrap(
			api.GET('/api/v1/jobs', {
				params: {
					query: { state: [...STATES[view]], kind: kind || undefined, offset, limit }
				}
			})
		);
		return { items: found.items, total: found.total };
	}, rememberedPageSize('jobs'));

	const counts = loader(
		() => unwrap(api.GET('/api/v1/jobs/summary')),
		(found) => (summary = found)
	);
	const times = loader(
		() => unwrap(api.GET('/api/v1/jobs/durations')),
		(found) => (durations = found)
	);

	async function refresh() {
		void jobs.refresh();
		await counts.load();
	}

	onMount(() => {
		const fast = pollWhileVisible(refresh, POLL);
		const slow = pollWhileVisible(times.load, SLOW_POLL);
		return () => {
			fast();
			slow();
		};
	});

	function show(next: string) {
		view = next as View;
		void jobs.reload();
	}

	function choose(next: string) {
		kind = next as JobKind | '';
		void jobs.reload();
	}

	async function retry(job: Job) {
		if (busy) return;
		busy = job.id;
		try {
			if (job.retry === 'document' && job.document) {
				await unwrap(
					api.POST('/api/v1/documents/{id}/retry', { params: { path: { id: job.document.id } } })
				);
				toast.success(m.jobs_retry_document());
			} else {
				await unwrap(api.POST('/api/v1/jobs/{id}/retry', { params: { path: { id: job.id } } }));
				toast.success(m.jobs_retry_queued());
			}
			await refresh();
		} catch (failure) {
			toast.error(describeError(failure));
		} finally {
			busy = null;
		}
	}

	const now = $derived(summary ? new Date(summary.now) : new Date());
	const all = $derived(summary ? totals(summary.kinds) : null);
	const done = $derived((durations?.kinds ?? []).filter((item) => !kind || item.kind === kind));
	const keptSince = $derived(
		summary ? formatDate(summary.kept_since, { dateStyle: 'medium' }) : ''
	);
	const still = $derived(summary ? workersStill(summary) : false);
	const lastStarted = $derived(
		summary?.last_started_at
			? m.jobs_worker_last({
					ago: formatDuration(secondsBetween(summary.last_started_at, now))
				})
			: m.jobs_worker_never()
	);
	const kindOptions = $derived([
		{ value: '', label: m.jobs_kind_all() },
		...(summary?.kinds ?? [])
			.map((item) => ({ value: item.kind, label: kindLabel(item.kind) }))
			.sort((a, b) => a.label.localeCompare(b.label))
	]);
	const anyRetry = $derived(jobs.items.some((job) => job.retry));
	const title = $derived(
		view === 'open'
			? m.jobs_open_title()
			: view === 'failed'
				? m.jobs_failed_title()
				: m.jobs_done_title({ date: keptSince })
	);
	const info = $derived(
		view === 'open'
			? m.jobs_open_info()
			: view === 'failed'
				? m.jobs_failed_info()
				: m.jobs_done_info()
	);
	const dueColumn = $derived(
		view === 'open'
			? m.jobs_col_due()
			: view === 'failed'
				? m.jobs_col_failed_at()
				: m.jobs_col_finished()
	);
	// That nothing is there: of any kind, or of the one chosen.
	const none = $derived.by(() => {
		const since = { date: keptSince };
		if (view === 'open') return kind ? m.jobs_none_open_kind() : m.jobs_none_open();
		if (view === 'failed') return kind ? m.jobs_none_failed_kind(since) : m.jobs_none_failed(since);
		return kind ? m.jobs_none_done_kind(since) : m.jobs_none_done(since);
	});

	const TONES: Record<JobState, Tone> = {
		running: 'primary',
		due: 'muted',
		planned: 'note',
		failed: 'red',
		done: 'green'
	};
	const NUMBER = 'text-right tabular-nums';
</script>

<div class="flex flex-col gap-6">
	<!-- A failed reload: said above what was read before, which stays (web/DESIGN.md, "States"). -->
	<PanelState problem={counts.problem} loading={!summary} onretry={counts.load} />
	{#if summary && all}
		<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
			<p class="flex items-center gap-2.5">
				<span
					aria-hidden="true"
					class={cn('size-2.5 rounded-full', TONE_HALO[still ? 'yellow' : 'green'])}
				></span>
				<span>
					<span class="font-medium">{still ? m.jobs_worker_stale() : m.jobs_worker_active()}</span>
					<span class="text-muted-foreground">· {lastStarted}</span>
				</span>
			</p>
			<span class="text-meta text-muted-foreground">{m.jobs_refreshing()}</span>
		</div>

		<div class="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
			{#each [['running', m.jobs_hint_running()], ['due', m.jobs_hint_due()], ['planned', m.jobs_hint_planned()], ['failed', m.jobs_hint_kept( { date: keptSince } )], ['done', m.jobs_hint_kept( { date: keptSince } )]] as const as [state, hint] (state)}
				<StatTile
					value={formatNumber(all[state])}
					label={STATE_LABELS[state]()}
					{hint}
					tone={state === 'failed' && all.failed > 0 ? 'red' : state === 'done' ? 'quiet' : 'plain'}
				/>
			{/each}
		</div>

		<div class="flex flex-wrap items-center justify-between gap-3">
			<Segmented
				label={m.jobs_view()}
				value={view}
				onchange={show}
				options={[
					{
						value: 'open',
						label: m.jobs_view_open(),
						count: formatNumber(all.running + all.due + all.planned)
					},
					{ value: 'failed', label: m.jobs_view_failed(), count: formatNumber(all.failed) },
					{ value: 'done', label: m.jobs_view_done(), count: formatNumber(all.done) }
				]}
			/>
			<!-- On a phone the kinds fill the row beside "Wartung". -->
			<div class="flex items-center gap-2 max-sm:w-full">
				<Select
					aria-label={m.jobs_kind()}
					class="w-auto min-w-48 max-sm:min-w-0 max-sm:flex-1"
					value={kind}
					onchange={choose}
					options={kindOptions}
				/>
				{#if session.may('manage:system')}
					<Button variant="outline" onclick={() => (maintaining = true)}>
						<Wrench aria-hidden="true" />{m.maintenance_title()}
					</Button>
				{/if}
			</div>
		</div>

		<Card.Root as="section" size="lg">
			<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
				<SectionTitle size="card" tip={{ name: title, text: info }}>{title}</SectionTitle>
				{#if view !== 'open'}
					<span class="text-meta text-muted-foreground">
						{m.jobs_kept_since({ date: keptSince })}
					</span>
				{/if}
			</div>
			<!-- Also above a page read before: another page that failed leaves its rows. -->
			{#if jobs.error}
				<div class="mt-3">
					<LoadProblem problem={describeError(jobs.error)} onretry={() => jobs.reload()} />
				</div>
			{/if}
			{#if jobs.empty}
				<EmptyNote size="line">{none}</EmptyNote>
			{:else if jobs.items.length}
				<div class="mt-3">
					<Table.Root label={m.system_tab_jobs()} class="min-w-[760px] text-meta">
						<Table.Header>
							<Table.Row class="text-xs text-muted-foreground">
								<Table.Head class="pl-0">{m.jobs_col_kind()}</Table.Head>
								<Table.Head>{m.jobs_col_status()}</Table.Head>
								<Table.Head>{m.jobs_col_document()}</Table.Head>
								<Table.Head>{dueColumn}</Table.Head>
								<Table.Head class={NUMBER}>{m.jobs_col_attempts()}</Table.Head>
								<Table.Head class={NUMBER}>{m.jobs_col_wait_time()}</Table.Head>
								<Table.Head class={cn(NUMBER, !anyRetry && 'pr-0')}>
									{m.jobs_col_run_time()}
								</Table.Head>
								{#if anyRetry}
									<Table.Head class="pr-0">
										<span class="sr-only">{m.jobs_col_actions()}</span>
									</Table.Head>
								{/if}
							</Table.Row>
						</Table.Header>
						<Table.Body>
							{#each jobs.items as job (job.id)}
								<Table.Row class={cn(job.error && 'border-b-0')}>
									<Table.Cell class="pl-0 font-medium">
										{job.node ? NODE_LABELS[job.node]() : kindLabel(job.kind)}
									</Table.Cell>
									<Table.Cell>
										<StatusBadge tone={TONES[job.state]} label={STATE_LABELS[job.state]()} />
									</Table.Cell>
									<Table.Cell class="max-w-[22rem]">
										{#if job.document}
											{@const shown = job.document}
											<BeamTitle
												title={shown.title}
												class="max-w-full"
												onview={() =>
													openBeam(
														jobs.items.flatMap((each) => (each.document ? [each.document.id] : [])),
														shown.id,
														m.system_tab_jobs()
													)}
											/>
										{:else if job.document_hidden}
											<span class="text-muted-foreground italic">{m.jobs_hidden_document()}</span>
										{:else if job.contact}
											{job.contact}
										{:else}
											<span class="text-muted-foreground">–</span>
										{/if}
									</Table.Cell>
									<Table.Cell class="text-muted-foreground tabular-nums">
										{jobDue(job, now)}
									</Table.Cell>
									<Table.Cell class={NUMBER}>{formatNumber(job.attempts)}</Table.Cell>
									<Table.Cell class={cn(NUMBER, 'text-muted-foreground')}>
										{jobWait(job, now)}
									</Table.Cell>
									<Table.Cell class={cn(NUMBER, !anyRetry && 'pr-0')}>
										{jobRun(job, now)}
									</Table.Cell>
									{#if anyRetry}
										<Table.Cell class="w-px py-1 pr-0 text-right">
											{#if job.retry}
												<Button
													size="sm"
													variant="outline"
													busy={busy !== null}
													onclick={() => retry(job)}
												>
													<RotateCw aria-hidden="true" />{m.jobs_retry()}
												</Button>
											{/if}
										</Table.Cell>
									{/if}
								</Table.Row>
								{#if job.error}
									<Table.Row>
										<Table.Cell
											colspan={anyRetry ? 8 : 7}
											class="pt-0 pl-0 text-xs whitespace-normal {TONE_TEXT.red}"
										>
											{m.jobs_last_error()} <span class="font-mono">{job.error}</span>
										</Table.Cell>
									</Table.Row>
								{/if}
							{/each}
						</Table.Body>
					</Table.Root>
				</div>
				<div class="mt-4">
					<Pagination
						page={jobs.page}
						total={jobs.total}
						size={jobs.size}
						table="jobs"
						onchange={(page) => jobs.go(page)}
						onsize={(size) => jobs.resize(size)}
					/>
				</div>
			{:else}
				<Loading class="mt-3" />
			{/if}
		</Card.Root>

		{#if view === 'done'}
			<Card.Root as="section" size="lg">
				<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
					<SectionTitle
						size="card"
						tip={{ name: m.jobs_durations_title(), text: m.jobs_durations_info() }}
					>
						{m.jobs_durations_title()}
					</SectionTitle>
					<span class="text-meta text-muted-foreground">
						{m.jobs_kept_since({ date: keptSince })}
					</span>
				</div>
				<div class="mt-3 flex flex-col gap-4">
					<PanelState
						problem={times.problem}
						loading={!durations}
						empty={done.length === 0 ? none : null}
						size="line"
						onretry={times.load}
					/>
					{#if done.length > 0}
						<Table.Root label={m.jobs_durations_title()} class="min-w-[560px] text-meta">
							<Table.Header>
								<Table.Row class="text-xs text-muted-foreground">
									<Table.Head class="pl-0">{m.jobs_col_kind()}</Table.Head>
									<Table.Head class={NUMBER}>{m.jobs_col_count()}</Table.Head>
									<Table.Head class={NUMBER}>{m.jobs_col_wait()}</Table.Head>
									<Table.Head class={NUMBER}>{m.jobs_col_run()}</Table.Head>
									<Table.Head class={cn(NUMBER, 'pr-0')}>{m.jobs_col_run_p90()}</Table.Head>
								</Table.Row>
							</Table.Header>
							<Table.Body>
								{#each done as item (item.kind)}
									<Table.Row>
										<Table.Cell class="pl-0 font-medium">{kindLabel(item.kind)}</Table.Cell>
										<Table.Cell class={NUMBER}>{formatNumber(item.count)}</Table.Cell>
										<Table.Cell class={cn(NUMBER, 'text-muted-foreground')}>
											{formatMs(item.wait_median_ms)}
										</Table.Cell>
										<Table.Cell class={NUMBER}>
											{formatMs(item.run_median_ms)}
										</Table.Cell>
										<Table.Cell class={cn(NUMBER, 'pr-0 text-muted-foreground')}>
											{formatMs(item.run_p90_ms)}
										</Table.Cell>
									</Table.Row>
								{/each}
							</Table.Body>
						</Table.Root>
					{/if}
				</div>
			</Card.Root>
		{/if}

		{#if session.may('manage:system')}
			<MaintenanceDialog bind:open={maintaining} {summary} onqueued={refresh} />
		{/if}
	{/if}
</div>
