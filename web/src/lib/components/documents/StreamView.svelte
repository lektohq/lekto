<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import { documentHref } from '#lib/addresses.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import CalendarClock from '@lucide/svelte/icons/calendar-clock';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronUp from '@lucide/svelte/icons/chevron-up';
	import CornerDownRight from '@lucide/svelte/icons/corner-down-right';
	import { tick, untrack } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import CutText from '#lib/components/CutText.svelte';
	import DocumentLink from '#lib/components/DocumentLink.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Tip from '#lib/components/Tip.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { describeError } from '#lib/errors.ts';
	import type { apiQuery } from '#lib/filters.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { serverDay } from '#lib/server-day.svelte.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import {
		axisOf,
		inMonth,
		laneTitle,
		monthOf,
		openingMonth,
		type StreamDocument,
		type StreamLane,
		type StreamOut
	} from '#lib/stream.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import Loading from '#lib/components/Loading.svelte';

	// The documents of the filters in lanes: a series with its relation target at the
	// start and its expected document at the end, branches off it, chains, and the rest. On the
	// desktop the months run from left to right, opened at the newest end; on a phone each lane
	// runs down, newest first. Lanes beyond the limit come folded and open on demand. `version`
	// changes when documents change: the stream loads again, and stays where the person looks
	// (the month scrolled to, the lanes unfolded). Only the stream of other filters opens anew.
	// `onread` hears each time its lanes have been read, and for which `query`.
	let {
		query,
		lookup,
		version = 0,
		onread
	}: {
		query: ReturnType<typeof apiQuery>;
		lookup: Lookup | null;
		version?: number;
		onread?: (query: ReturnType<typeof apiQuery>) => void;
	} = $props();

	let stream = $state<StreamOut | null>(null);
	let problem = $state<string | null>(null);
	let attempt = $state(0);
	let expanded = $state(false);
	let scroller = $state<HTMLDivElement | null>(null);
	// Grows with the stream of another query than the one shown; the same one read again
	// (an event, a retry) does not count.
	let opened = $state(0);
	let openedFor: string | null = null;
	// The query by its content: the same filters in another address ask for nothing.
	const key = $derived(JSON.stringify(query));

	$effect(() => {
		const asked = key;
		void attempt;
		void version;
		let current = true;
		const params = { query: untrack(() => query) };
		void unwrap(api.GET('/api/v1/documents/stream', { params })).then(
			(found) => {
				if (!current) return;
				stream = found;
				problem = null;
				if (asked !== openedFor) {
					openedFor = asked;
					opened++;
				}
				onread?.(params.query);
			},
			(error) => {
				if (current) problem = describeError(error);
			}
		);
		return () => {
			current = false;
		};
	});

	const axis = $derived(stream ? axisOf(stream) : []);

	// A new stream opens with the newest document's month (or today's) at the right edge, not
	// an expected date far ahead; folded lanes closed.
	$effect(() => {
		if (opened === 0) return;
		const month = untrack(() => (stream ? openingMonth(stream, axis, serverDay.today()) : null));
		expanded = false;
		void tick().then(() => {
			if (!scroller) return;
			const column = month ? scroller.querySelector<HTMLElement>(`[data-month="${month}"]`) : null;
			scroller.scrollLeft = column
				? column.getBoundingClientRect().right -
					scroller.getBoundingClientRect().left -
					scroller.clientWidth
				: scroller.scrollWidth;
		});
	});
	// The lane names, then one column per month (a narrow one per gap). The grid is at least
	// as wide as its columns; wider, the months share the room.
	const columns = $derived(
		`13rem ${axis.map((column) => (column.kind === 'gap' ? '3rem' : 'minmax(7.5rem, 1fr)')).join(' ')}`
	);
	const minWidth = $derived(
		`calc(13rem + ${axis.filter((column) => column.kind === 'month').length} * 7.5rem + ${axis.filter((column) => column.kind === 'gap').length} * 3rem)`
	);
	const lanes = $derived(stream?.lanes ?? []);
	const folded = $derived(lanes.filter((lane) => lane.folded).length);
	const firstFolded = $derived(lanes.findIndex((lane) => lane.folded));

	function joined(lane: StreamLane): string | null {
		if (lane.parent === null || lane.parent === undefined) return null;
		const parent = lanes[lane.parent];
		const document = [
			...(parent?.documents ?? []),
			...(parent?.target ? [parent.target] : [])
		].find((item) => item.id === lane.joins);
		return document ? m.stream_joins({ title: document.title }) : null;
	}

	const monthLabel = (month: string) =>
		formatDate(`${month}-01`, { month: 'short', year: '2-digit' });
	const gapLabel = (months: number) => m.stream_gap({ count: formatNumber(months) });
	const short = (document: StreamDocument) =>
		formatDate(document.day, { day: '2-digit', month: '2-digit' });
	/** Newest first, as on a phone: the expected one on top, the target at the bottom. */
	const newestFirst = (lane: StreamLane) => [...lane.documents].reverse();
	const shown = (lane: StreamLane) => expanded || !lane.folded;

	/** A chip in the Beam, paging through its lane: its documents and its target. */
	function view(lane: StreamLane, id: string) {
		const ids = [
			...lane.documents.map((each) => each.id),
			...(lane.target ? [lane.target.id] : [])
		];
		openBeam(ids, id, laneTitle(lane, lookup));
	}
</script>

<!-- A chip is a small card (web/DESIGN.md, "Beam"): a click shows it in the Beam, a double click
     or a long press opens it. -->
{#snippet chip(lane: StreamLane, document: StreamDocument, target = false)}
	<DocumentLink
		href={documentHref(document.id)}
		class={[
			'flex min-w-0 flex-col rounded-lg border bg-card px-2 py-1 text-xs hover:bg-accent',
			target && 'border-brand'
		]
			.filter(Boolean)
			.join(' ')}
		onview={() => view(lane, document.id)}
	>
		<CutText text={document.title} class="truncate font-medium" />
		<span class="text-muted-foreground">
			{target ? `${m.stream_target()} · ` : ''}{short(document)}{document.lane === null
				? ` · ${m.inbox_processing()}`
				: ''}
		</span>
	</DocumentLink>
{/snippet}

{#snippet expected(lane: StreamLane)}
	{#if lane.expected}
		{@const overdue = lane.expected.state === 'overdue'}
		<div
			class={[
				'flex items-center gap-1 rounded-lg border border-dashed px-2 py-1 text-xs',
				overdue ? 'border-destructive text-destructive' : 'text-muted-foreground'
			]}
		>
			<CalendarClock class="size-3.5 shrink-0" aria-hidden="true" />
			<div class="flex min-w-0 flex-col">
				{#if overdue}<span class="truncate font-medium">{m.expected_overdue()}</span>{/if}
				<span class="truncate">
					{m.stream_expected({ date: formatDate(lane.expected.next_date) })}
				</span>
			</div>
		</div>
	{/if}
{/snippet}

{#snippet toggle()}
	<Button
		variant="ghost"
		size="sm"
		class="text-muted-foreground"
		aria-expanded={expanded}
		onclick={() => (expanded = !expanded)}
	>
		{#if expanded}
			<ChevronUp aria-hidden="true" />
			{m.stream_fewer()}
		{:else}
			<ChevronDown aria-hidden="true" />
			{folded === 1 ? m.stream_more_one() : m.stream_more({ count: formatNumber(folded) })}
		{/if}
	</Button>
{/snippet}

{#if problem}
	<div class={[stream && 'mb-4']}><LoadProblem {problem} onretry={() => attempt++} /></div>
{/if}
{#if !stream}
	{#if !problem}<Loading />{/if}
{:else if lanes.length === 0}
	<EmptyNote>{m.stream_none()}</EmptyNote>
{:else}
	<div class="flex flex-col gap-3">
		{#if stream.truncated}
			<Alert.Root variant="warning" role="status">
				<Alert.Description>{m.stream_truncated()}</Alert.Description>
			</Alert.Root>
		{/if}
		{#if phone.current}
			<ul class="flex flex-col gap-3" aria-label={m.stream_lanes()}>
				{#each lanes as lane, index (index)}
					{#if index === firstFolded}
						<li>{@render toggle()}</li>
					{/if}
					{#if shown(lane)}
						<li class={[cardVariants({ size: 'sm' }), lane.kind === 'branch' && 'ml-4']}>
							<p class="flex items-center gap-1 text-sm font-semibold">
								{#if lane.kind === 'branch'}
									<CornerDownRight class="size-4 text-muted-foreground" aria-hidden="true" />
								{/if}
								{laneTitle(lane, lookup)}
							</p>
							{#if joined(lane)}
								<p class="text-xs text-muted-foreground">{joined(lane)}</p>
							{:else if lane.number}
								<p class="font-mono text-xs text-muted-foreground">{lane.number.value}</p>
							{/if}
							<ol class="mt-2 flex flex-col gap-1.5 border-l-2 border-border pl-3">
								{#if lane.expected}<li>{@render expected(lane)}</li>{/if}
								{#each newestFirst(lane) as document (document.id)}
									<li>{@render chip(lane, document)}</li>
								{/each}
								{#if lane.target}<li>{@render chip(lane, lane.target, true)}</li>{/if}
							</ol>
						</li>
					{/if}
				{/each}
			</ul>
		{:else}
			<Card.Root size="flush" class="overflow-x-auto" bind:ref={scroller} data-stream-scroller>
				<div
					class="grid"
					style:grid-template-columns={columns}
					style:min-width={minWidth}
					role="table"
					aria-label={m.stream_lanes()}
				>
					<div role="row" class="contents">
						<div
							role="columnheader"
							class="sticky left-0 z-10 border-r border-b bg-card px-3 py-2 text-xs font-semibold text-muted-foreground"
						>
							{m.stream_lanes()}
						</div>
						{#each axis as column (column.kind === 'gap' ? column.from : column.month)}
							{#if column.kind === 'gap'}
								<Tip text={gapLabel(column.months)}>
									{#snippet children(props)}
										<div
											{...props}
											role="columnheader"
											class="border-b border-l bg-muted/40 px-2 py-2 text-center text-xs font-semibold text-muted-foreground"
											aria-label={gapLabel(column.months)}
										>
											…
										</div>
									{/snippet}
								</Tip>
							{:else}
								<div
									role="columnheader"
									class="border-b border-l px-2 py-2 text-xs font-semibold text-muted-foreground"
									data-month={column.month}
								>
									{monthLabel(column.month)}
								</div>
							{/if}
						{/each}
					</div>
					{#each lanes as lane, index (index)}
						{#if index === firstFolded}
							<div role="row" class="contents">
								<div
									role="cell"
									class="sticky left-0 z-10 border-r border-b bg-card px-2 py-1"
									style:grid-column="1 / -1"
								>
									{@render toggle()}
								</div>
							</div>
						{/if}
						{#if shown(lane)}
							<div role="row" class="contents">
								<div
									role="rowheader"
									class="sticky left-0 z-10 flex flex-col justify-center border-r border-b bg-card px-3 py-2"
								>
									<span
										class={[
											'flex items-center gap-1 text-sm font-medium',
											lane.kind === 'branch' && 'pl-3'
										]}
									>
										{#if lane.kind === 'branch'}
											<CornerDownRight
												class="size-3.5 shrink-0 text-muted-foreground"
												aria-hidden="true"
											/>
										{/if}
										<CutText text={laneTitle(lane, lookup)} class="line-clamp-2 break-words" />
									</span>
									<!-- What a branch refers to stands there, as on a phone: not only on hover. -->
									{#if joined(lane)}
										<span class="line-clamp-2 pl-3 text-xs break-words text-muted-foreground">
											{joined(lane)}
										</span>
									{:else if lane.number}
										<span class="truncate font-mono text-xs text-muted-foreground">
											{lane.number.value}
										</span>
									{/if}
								</div>
								{#each axis as column (column.kind === 'gap' ? column.from : column.month)}
									{#if column.kind === 'gap'}
										<div role="cell" class="border-b border-l bg-muted/40"></div>
									{:else}
										<div role="cell" class="flex min-w-0 flex-col gap-1 border-b border-l p-1.5">
											{#if lane.target && monthOf(lane.target.day) === column.month}
												{@render chip(lane, lane.target, true)}
											{/if}
											{#each inMonth(lane, column.month) as document (document.id)}
												{@render chip(lane, document)}
											{/each}
											{#if lane.expected && monthOf(lane.expected.next_date) === column.month}
												{@render expected(lane)}
											{/if}
										</div>
									{/if}
								{/each}
							</div>
						{/if}
					{/each}
				</div>
			</Card.Root>
		{/if}
	</div>
{/if}
