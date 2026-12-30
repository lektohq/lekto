<script lang="ts">
	import { LANE_LABELS } from '#lib/components/LaneBadge.svelte';
	import DetailList, { type DetailRow } from '#lib/components/DetailList.svelte';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import type { components } from '#lib/api/schema.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { formatDuration } from '#lib/duration.ts';
	import { formatNumber, formatMoment } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { glanceSeconds, type Glance } from '#lib/runs.ts';
	import { TONE_TEXT } from '#lib/tones.ts';
	import { cn } from '#lib/utils.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';

	type Status = components['schemas']['ProcessingStatus'];

	// The runs of a document in a box: the list to
	// choose one from (where there is more than one), how the chosen one stands or ended, when
	// it began, how long it took, the language model's tokens in it; and "Neu verarbeiten".
	let {
		runs,
		shown,
		glanceOf,
		tokens,
		canReprocess,
		onchoose,
		onreprocess
	}: {
		/** The latest first. */
		runs: readonly number[];
		shown: number;
		glanceOf: (run: number) => Glance;
		tokens: { input: number; output: number } | null;
		canReprocess: boolean;
		onchoose: (run: number) => void;
		onreprocess: () => void;
	} = $props();

	const statusLabel: Record<Status, () => string> = {
		processing: LANE_LABELS.running,
		review: LANE_LABELS.yellow,
		failed: m.outcome_failed,
		completed: LANE_LABELS.green
	};
	const statusText: Record<Status, string> = {
		processing: TONE_TEXT.running,
		review: TONE_TEXT.yellow,
		failed: TONE_TEXT.red,
		completed: TONE_TEXT.green
	};

	const current = $derived(glanceOf(shown));
	const length = (value: Glance) => {
		const seconds = glanceSeconds(value);
		return seconds === null ? null : formatDuration(seconds);
	};

	const rows = $derived.by(() => {
		const facts: DetailRow[] = [[m.log_status(), statusLabel[current.status]()]];
		if (current.started) {
			facts.push([m.log_started(), formatMoment(current.started, 'medium', true)]);
		}
		const took = length(current);
		if (took) facts.push([m.log_duration(), took]);
		if (tokens) {
			facts.push([
				m.log_tokens(),
				m.log_tokens_sum({
					input: formatNumber(tokens.input),
					output: formatNumber(tokens.output)
				})
			]);
		}
		return facts;
	});
</script>

<Card.Root as="section" aria-labelledby="runs-heading" class="flex min-w-0 flex-col gap-4">
	{#if runs.length > 1}
		<SectionTitle size="card" id="runs-heading">{m.log_runs()}</SectionTitle>
		<ul class="-mx-2 -mt-2 flex max-h-80 flex-col gap-0.5 overflow-y-auto">
			{#each runs as run (run)}
				{const glance = $derived(run === shown ? current : glanceOf(run))}
				{const took = $derived(length(glance))}
				<li>
					<button
						type="button"
						aria-pressed={run === shown}
						onclick={() => onchoose(run)}
						class={cn(
							'flex min-h-11 w-full flex-col justify-center rounded-lg px-2 py-1.5 text-left text-sm transition-colors',
							run === shown ? 'bg-secondary' : 'hover:bg-secondary/60'
						)}
					>
						<span class="flex flex-wrap items-baseline gap-x-2">
							<span class="font-medium">{m.log_run({ run })}</span>
							<span class={statusText[glance.status]}>{statusLabel[glance.status]()}</span>
						</span>
						{#if glance.started}
							<span class="whitespace-nowrap text-muted-foreground tabular-nums">
								{[formatMoment(glance.started), took].filter(Boolean).join(' · ')}
							</span>
						{/if}
					</button>
				</li>
			{/each}
		</ul>
	{:else}
		<SectionTitle size="card" id="runs-heading">{m.log_run({ run: shown })}</SectionTitle>
	{/if}
	<DetailList {rows} class={cn('tabular-nums', runs.length > 1 && 'border-t border-muted pt-4')} />
	{#if canReprocess}
		<div class="border-t border-muted pt-4">
			<Button variant="outline" onclick={onreprocess}>
				<RefreshCw aria-hidden="true" />
				{m.reprocess_title()}
			</Button>
		</div>
	{/if}
</Card.Root>
