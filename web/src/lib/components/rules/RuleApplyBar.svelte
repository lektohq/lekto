<script lang="ts">
	import { ruleHref, systemHref } from '#lib/addresses.ts';
	import { TONE_HALO } from '#lib/tones.ts';
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-rules.md`.
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ChevronsDown from '@lucide/svelte/icons/chevrons-down';
	import CircleStop from '@lucide/svelte/icons/circle-stop';
	import Info from '@lucide/svelte/icons/info';
	import ListTodo from '@lucide/svelte/icons/list-todo';
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';
	import Play from '@lucide/svelte/icons/play';
	import Power from '@lucide/svelte/icons/power';
	import { bulkDocuments } from '#lib/bulk.ts';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.ts';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import { Progress } from '#lib/components/ui/progress/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { aheadText, applicationResult, type Application } from '#lib/rules/apply.ts';
	import { cn } from '#lib/utils.ts';

	// The bar of a rule's dry run (web/DESIGN.md, "Choosing many"). While choosing: a box that
	// chooses every document without a conflict, how many are chosen, how far the dry run has
	// loaded ("Anhalten" while it loads, "Weiter laden" once stopped), and "Anwenden", with
	// "Aktivieren und anwenden" while the rule is paused. Once applied, how far the application
	// has come in place of all that: waiting for the worker (what comes before it, or that no
	// worker takes jobs), running, done or stopped. One application takes at most `limit`
	// documents: with more hits the bar says so (the rest goes in a further run), and with more
	// chosen by hand it does not apply.
	let {
		chosen,
		allChosen,
		lookedAt,
		total,
		loaded,
		conflicts,
		limit,
		loading,
		complete,
		offerSwitchOn,
		busy,
		application,
		waiting,
		rule,
		onchoose,
		onstop,
		onmore,
		onapply,
		ondetails
	}: {
		/** Documents chosen, conflicts accepted included. */
		chosen: number;
		/** Every loaded document without a conflict is chosen. */
		allChosen: boolean;
		/** Documents the dry run has looked at. */
		lookedAt: number;
		/** Documents it looks at in all (those the rule's conditions leave); null before the
		 * first page. */
		total: number | null;
		/** Of them, those the rule would change. */
		loaded: number;
		/** Of them, those with a conflict. */
		conflicts: number;
		/** Documents one application takes at most; null while unknown. */
		limit: number | null;
		/** The dry run loads its next pages. */
		loading: boolean;
		/** The dry run has every document. */
		complete: boolean;
		/** The rule is paused and the reader may switch it on. */
		offerSwitchOn: boolean;
		/** Applying is being started. */
		busy: boolean;
		application: Application | null;
		/** What a queued application waits for (`GET /jobs/summary`), once known. */
		waiting: { jobs: number; still: boolean } | null;
		/** The rule's id, for the way back to it. */
		rule: string;
		onchoose: (all: boolean) => void;
		onstop: () => void;
		onmore: () => void;
		onapply: (switchOn: boolean) => void;
		ondetails: (application: Application) => void;
	} = $props();

	const finished = $derived(application?.status === 'done' || application?.status === 'failed');
	const count = $derived.by(() => {
		switch (application?.status) {
			case undefined:
				return m.selection_selected({ count: formatNumber(chosen) });
			case 'queued':
				return waiting?.still ? m.jobs_worker_stale() : m.rule_apply_waiting();
			case 'running':
				return m.rule_apply_running();
			case 'done':
				return m.rule_apply_done();
			case 'failed':
				return m.rule_apply_failed();
		}
	});
	const stopped = $derived(!loading && !complete);
	const over = $derived(limit !== null && chosen > limit);
	// More hits without a conflict than one application takes.
	const limited = $derived(limit !== null && loaded - conflicts > limit);
	// On a desktop the bar has room for an icon button before the count; a box or a mark stands
	// where its text would start.
	const inset = $derived(phone.current ? undefined : 'ml-2.5');
	// What a screen reader is told, in one region that stays: the end of the dry run or that it
	// stopped, not every page of it; then what the application waits for and how it ended. The
	// progress and a failure say themselves.
	const said = $derived.by(() => {
		if (!application) {
			if (loading) return '';
			const found = { checked: formatNumber(lookedAt), total: formatNumber(total ?? 0) };
			if (stopped) return m.rule_preview_stopped({ ...found, count: formatNumber(loaded) });
			const sum = m.rule_preview_total({ documents: bulkDocuments(loaded) });
			return conflicts > 0
				? `${sum} · ${m.rule_preview_conflicts({ count: formatNumber(conflicts) })}`
				: sum;
		}
		if (application.status === 'queued') {
			const ahead = waiting
				? waiting.still
					? m.rule_apply_no_worker()
					: aheadText(waiting.jobs)
				: '';
			return `${ahead} ${m.rule_apply_leave()}`.trim();
		}
		return application.status === 'done' ? applicationResult(application) : '';
	});
	const progress = $derived(
		application
			? m.bulk_running({
					done: formatNumber(application.done),
					total: formatNumber(application.total)
				})
			: ''
	);
</script>

{#snippet lead()}
	{#if !application}
		<ChoiceBox
			class={inset}
			checked={allChosen}
			disabled={loaded - conflicts === 0}
			aria-label={m.rule_preview_select_all()}
			onchange={(event) => onchoose(event.currentTarget.checked)}
		/>
	{:else if application.status === 'queued' && waiting?.still}
		<!-- As the page "System" says it (web/DESIGN.md, "Colour roles": lane colours mean state). -->
		<span aria-hidden="true" class={cn('size-2.5 shrink-0 rounded-full', TONE_HALO.yellow, inset)}
		></span>
	{:else if application.status === 'queued'}
		<LoaderCircle
			class={cn('size-4 shrink-0 text-muted-foreground motion-safe:animate-spin', inset)}
			aria-hidden="true"
		/>
	{/if}
{/snippet}

{#snippet hint()}
	{#if !application}
		{#if loading && total === null}
			{m.rule_preview_starting()}
		{:else if loading}
			{m.rule_preview_loading({
				checked: formatNumber(lookedAt),
				total: formatNumber(total ?? 0),
				count: formatNumber(loaded)
			})}
		{:else if stopped}
			{m.rule_preview_stopped({
				checked: formatNumber(lookedAt),
				total: formatNumber(total ?? 0),
				count: formatNumber(loaded)
			})}
		{:else}
			{m.rule_preview_total({ documents: bulkDocuments(loaded) })}{#if conflicts > 0}
				· {m.rule_preview_conflicts({ count: formatNumber(conflicts) })}{/if}
		{/if}
		{#if over}
			<span class="text-destructive" role="alert">
				{m.rule_apply_over({ max: formatNumber(limit ?? 0) })}
			</span>
		{:else if limited}
			<span>{m.rule_apply_limit({ max: formatNumber(limit ?? 0) })}</span>
		{/if}
	{:else if application.status === 'queued'}
		<span>
			{#if waiting}{waiting.still ? m.rule_apply_no_worker() : aheadText(waiting.jobs)}{/if}
			{m.rule_apply_leave()}
		</span>
	{:else if application.status === 'running'}
		<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
			<Progress
				value={application.done}
				max={Math.max(application.total, 1)}
				class="max-w-48"
				aria-label={progress}
			/>
			<span class="tabular-nums" aria-live="polite">{progress}</span>
			<span>{m.rule_apply_leave()}</span>
		</span>
	{:else if application.status === 'failed'}
		<span class="text-destructive" role="alert">
			{application.error ?? ''}
			{applicationResult(application)}
		</span>
	{:else}
		<span>{applicationResult(application)}</span>
	{/if}
{/snippet}

{#snippet trail()}
	{#if !application && loading}
		<Button variant="ghost" size="sm" onclick={onstop}>
			<CircleStop aria-hidden="true" />
			{m.rule_preview_stop()}
		</Button>
	{:else if !application && stopped}
		<Button variant="ghost" size="sm" onclick={onmore}>
			<ChevronsDown aria-hidden="true" />
			{m.rule_preview_more()}
		</Button>
	{/if}
{/snippet}

{#snippet actions()}
	{#if !application}
		<Button
			variant={offerSwitchOn ? 'outline' : 'default'}
			size="sm"
			{busy}
			disabled={loading || chosen === 0 || over}
			onclick={() => onapply(false)}
		>
			<Play aria-hidden="true" />
			{m.rule_apply_action()}
		</Button>
		{#if offerSwitchOn}
			<Button
				size="sm"
				{busy}
				disabled={loading || chosen === 0 || over}
				onclick={() => onapply(true)}
			>
				<Power aria-hidden="true" />
				{m.rule_switch_on_apply()}
			</Button>
		{/if}
	{:else if application.status === 'queued'}
		<a href={systemHref('jobs')} class={cn(buttonVariants({ variant: 'ghost', size: 'sm' }))}>
			<ListTodo aria-hidden="true" />
			{m.rule_apply_jobs()}
		</a>
	{:else if finished}
		{#if application.skipped.length > 0}
			<Button variant="ghost" size="sm" onclick={() => ondetails(application)}>
				<Info aria-hidden="true" />
				{m.bulk_details()}
			</Button>
		{/if}
		<a href={ruleHref(rule)} class={cn(buttonVariants({ variant: 'outline', size: 'sm' }))}>
			<ArrowLeft aria-hidden="true" />
			{m.rule_apply_back()}
		</a>
	{/if}
{/snippet}

<span class="sr-only" role="status" aria-live="polite" data-testid="apply-said">{said}</span>
<SelectionBar
	{count}
	busy={busy || application?.status === 'running'}
	lead={!application || application.status === 'queued' ? lead : undefined}
	trail={!application && !complete ? trail : undefined}
	{hint}
	actions={application?.status === 'running' ? undefined : actions}
/>
