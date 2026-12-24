<script lang="ts">
	import Activity from '@lucide/svelte/icons/activity';
	import { onMount } from 'svelte';
	import { systemHref } from '#lib/addresses.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import Figure from '#lib/components/overview/Figure.svelte';
	import Tile from '#lib/components/overview/Tile.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { type JobsSummary, kindLabel, totals, workersStill } from '#lib/jobs.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { TONE_ICONS } from '#lib/tones.ts';
	import { pollWhileVisible } from '#lib/visible.ts';

	// The jobs on the overview: the failed ones by kind (admins try them again on the page
	// "System"), else whether a worker takes jobs; no line under them. In a
	// tile half a phone wide a kind is cut short and "Kein Worker nimmt Jobs" wraps. Asked again
	// every 30 seconds while the page is in view.
	const POLL = 30_000;

	let summary = $state<JobsSummary | null>(null);
	let problem = $state<string | null>(null);

	const begin = latest();
	async function load() {
		const current = begin();
		try {
			const found = await unwrap(api.GET('/api/v1/jobs/summary'));
			if (!current()) return;
			summary = found;
			problem = null;
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	onMount(() => pollWhileVisible(load, POLL));

	const all = $derived(summary ? totals(summary.kinds) : null);
	const failed = $derived((summary?.kinds ?? []).filter((kind) => kind.failed > 0));
	const still = $derived(summary ? workersStill(summary) : false);
	const Failed = TONE_ICONS.red;
</script>

<Tile
	title={m.nav_system()}
	icon={Activity}
	href={systemHref('jobs')}
	go={m.overview_jobs_go()}
	{problem}
	loading={!summary}
	onretry={load}
>
	{#if all}
		{#if all.failed > 0}
			<Figure count={all.failed} label={m.overview_jobs_failed()} />
			<ul class="flex flex-wrap gap-1.5">
				{#each failed as kind (kind.kind)}
					<li class="max-w-full">
						<Badge variant="red" class="max-w-full">
							<Failed aria-hidden="true" /><span class="truncate">
								{m.overview_failed_kind({
									kind: kindLabel(kind.kind),
									count: formatNumber(kind.failed)
								})}
							</span>
						</Badge>
					</li>
				{/each}
			</ul>
		{:else if still}
			<p>
				<StatusBadge
					tone="yellow"
					size="md"
					label={m.jobs_worker_stale()}
					class="max-sm:h-auto max-sm:py-0.5 max-sm:whitespace-normal"
				/>
			</p>
		{:else}
			<p>
				<StatusBadge tone="green" size="md" label={m.overview_jobs_ok()} />
			</p>
		{/if}
	{/if}
</Tile>
