<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { PAGES, ruleHref, justSaved } from '#lib/addresses.ts';
	import { Chosen } from '#lib/chosen.svelte.ts';
	import RuleSwitch from '#lib/components/rules/RuleSwitch.svelte';
	import { dayOf } from '#lib/dates.ts';
	import { switchRule } from '#lib/rules/switch.ts';
	import { onDestroy, onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import RuleApplyBar from '#lib/components/rules/RuleApplyBar.svelte';
	import DryRunGroup from '#lib/components/rules/DryRunGroup.svelte';
	import RuleEffectChange from '#lib/components/rules/RuleEffectChange.svelte';
	import RuleEffects from '#lib/components/rules/RuleEffects.svelte';
	import DocumentThumb from '#lib/components/DocumentThumb.svelte';
	import NamesLine from '#lib/components/NamesLine.svelte';
	import { bulkDocuments } from '#lib/bulk.ts';
	import { formatDate } from '#lib/i18n.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import { openBeam } from '#lib/beam.svelte.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { workersStill, type JobsSummary } from '#lib/jobs.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { canApplyRule, canChangeRule } from '#lib/permissions.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import {
		ahead,
		applicationResult,
		applyRequest,
		chainLines,
		follow,
		groupPreview,
		hasConflict,
		ownEffects,
		isFinished,
		preselected,
		type Application,
		type PreviewItem
	} from '#lib/rules/apply.ts';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { cn } from '#lib/utils.ts';
	import { Choice, ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import PanelState from '#lib/components/PanelState.svelte';

	// A rule's dry run (web/DESIGN.md, "Choosing many"): what its current version would change on
	// existing documents, loaded page by page until all are there or the reader stops it; the
	// choice and the actions in the bar (`RuleApplyBar`), the rule's switch in the head. Applying
	// runs in the background; the bar follows it, and the link keeps it (`?application=`): coming
	// back shows it again. All of it is of the one rule: its page makes it anew for another.
	let { id }: { id: string } = $props();

	type Rule = components['schemas']['RuleOut'];
	const PAGE = 50;
	/** How often a queued application asks what comes before it. */
	const QUEUE_POLL = 5000;

	/** Right after saving: saved switched off, to switch on here or leave off. */
	const saved = $derived(justSaved(page.url.searchParams));

	let rule = $state<Rule | null>(null);
	const loader = new RuleLoader();
	const lookup = $derived(loader.lookup);
	const problem = $derived(loader.problem);
	let items = $state<PreviewItem[]>([]);
	let version = $state<number | null>(null);
	let cursor = $state<string | null>(null);
	let complete = $state(false);
	/** Documents the dry run has looked at so far, those without a change among them. */
	let lookedAt = $state(0);
	/** What the whole dry run looks at: the documents the rule's conditions leave. */
	let total = $state<number | null>(null);
	/** The dry run was started (coming back to an application shows none). */
	let started = $state(false);
	let loading = $state(false);
	let loadingAll = $state(false);
	let previewError = $state<string | null>(null);
	const chosen = new Chosen();
	const accepted = new Chosen();
	/** Documents one application takes at most (`max_documents` of the preview); null before
	 * the first page. Beyond it nothing is chosen by itself: the rest goes in a further run. */
	let limit = $state<number | null>(null);
	let busy = $state(false);
	let application = $state<Application | null>(null);
	let summary = $state<JobsSummary | null>(null);
	const stop = new AbortController();
	onDestroy(() => stop.abort());
	const here = stillHere();

	const spaces = $derived(lookup?.spaces ?? []);
	const changeable = $derived(rule !== null && canChangeRule(rule, session.user, spaces));
	const request = $derived(
		version === null ? null : applyRequest(version, items, chosen, accepted)
	);
	const count = $derived(request?.document_ids.length ?? 0);
	const plain = $derived(items.filter((item) => !hasConflict(item)));
	/** The documents by what the rule changes on them (web/DESIGN.md, "A rule's dry run"). */
	const groups = $derived(groupPreview(items));
	/** The groups folded away, by key. */
	const folded = new SvelteSet<string>();
	const allChosen = $derived(
		plain.length > 0 &&
			(plain.every((item) => chosen.has(item.document_id)) || (limit !== null && count >= limit))
	);
	const waiting = $derived(
		application?.status === 'queued' && summary
			? { jobs: ahead(summary), still: workersStill(summary) }
			: null
	);
	// From the start of the dry run on.
	const showBar = $derived(
		application !== null || items.length > 0 || (started && !complete && !previewError)
	);

	onMount(() => {
		const following = page.url.searchParams.get('application');
		void loader.load(
			() => unwrap(api.GET('/api/v1/rules/{id}', { params: { path: { id } } })),
			(found, loaded) => {
				rule = found;
				// Only who may apply the rule gets its preview.
				if (!canApplyRule(found, session.user, loaded.spaces)) {
					loader.refuse(m.error_forbidden());
					return;
				}
				if (following) void resume(following);
				else start();
			}
		);
	});

	/** The dry run from its start, every page of it. */
	function start() {
		started = true;
		restart();
		void all();
	}

	function restart() {
		items = [];
		version = null;
		cursor = null;
		complete = false;
		lookedAt = 0;
		total = null;
		chosen.clear();
		accepted.clear();
	}

	// The request in flight: a second call joins it instead of starting another.
	let pending: Promise<void> | null = null;

	/** The next page. It may hold no document and still have a next one. */
	function more(): Promise<void> {
		pending ??= nextPage().finally(() => (pending = null));
		return pending;
	}

	async function nextPage(): Promise<void> {
		if (complete) return;
		loading = true;
		try {
			const preview = await unwrap(
				api.POST('/api/v1/rules/{id}/apply/preview', {
					params: { path: { id } },
					body: { cursor, limit: PAGE }
				})
			);
			if (stop.signal.aborted) return;
			if (version !== null && preview.version !== version) {
				// The rule changed between pages: the dry run starts over.
				restart();
				toast.info(m.rule_preview_restarted());
				return;
			}
			version = preview.version;
			lookedAt += preview.looked_at;
			total = preview.total;
			items = [...items, ...preview.items];
			limit = preview.max_documents;
			const room = limit === null ? Infinity : limit - count;
			chosen.addAll(preselected(preview.items, room));
			cursor = preview.next_cursor;
			complete = cursor === null;
		} catch (error) {
			previewError = describeError(error);
		} finally {
			loading = false;
		}
	}

	/** Page after page, from where it stands, until all are there, the reader stops it or a page
	 * fails. */
	async function all() {
		previewError = null;
		loadingAll = true;
		while (loadingAll && !complete && !previewError && !stop.signal.aborted) await more();
		loadingAll = false;
	}

	async function setEnabled(enabled: boolean) {
		rule = await unwrap(
			api.PATCH('/api/v1/rules/{id}', { params: { path: { id } }, body: { enabled } })
		);
	}

	async function switchOne(enabled: boolean) {
		busy = true;
		rule = (await switchRule(id, enabled)) ?? rule;
		busy = false;
	}

	async function apply(switchOn: boolean) {
		if (!request) return;
		const still = here();
		busy = true;
		try {
			const started = await unwrap(
				api.POST('/api/v1/rules/{id}/apply', { params: { path: { id } }, body: request })
			);
			// Who left meanwhile sees no bar that says it.
			if (still()) void goto(`?application=${started.id}`, { replace: true, reset: false });
			else toast.info(m.rule_apply_running(), { description: rule?.name });
			// Switched on only once applying is taken: a refused application leaves the rule
			// paused, as it was. One that is taken runs, whatever becomes of the switch.
			if (switchOn) await setEnabled(true).catch(reportError);
			busy = false;
			await track(started);
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	/** Back on the page of an application started before: its progress, else a new dry run. */
	async function resume(applicationId: string) {
		try {
			const found = await unwrap(
				api.GET('/api/v1/rule-applications/{id}', { params: { path: { id: applicationId } } })
			);
			if (found.rule_id === id) {
				await track(found);
				return;
			}
		} catch (error) {
			reportError(error);
		}
		start();
	}

	/** Follow `started` until it is finished; one that finishes meanwhile says so in a toast. */
	async function track(started: Application) {
		application = started;
		void watchQueue();
		try {
			const last = await follow(
				started,
				(applicationId) =>
					unwrap(
						api.GET('/api/v1/rule-applications/{id}', { params: { path: { id: applicationId } } })
					),
				(current) => (application = current),
				stop.signal
			);
			if (!isFinished(started) && isFinished(last) && !stop.signal.aborted) tell(last);
		} catch (error) {
			reportError(error);
		}
	}

	/** While the application waits: what comes before it and whether a worker takes jobs. */
	async function watchQueue() {
		while (application?.status === 'queued' && !stop.signal.aborted) {
			try {
				summary = await unwrap(api.GET('/api/v1/jobs/summary'));
			} catch {
				// The bar says less until the next round.
			}
			await new Promise((resolve) => setTimeout(resolve, QUEUE_POLL));
		}
	}

	/** Shows the documents `finished` passed by, by the titles of the dry run; also once the page
	 * is left. */
	function detailsOf({ skipped }: Application): () => void {
		const titles = Object.fromEntries(items.map((item) => [item.document_id, item.title]));
		const names = { titles, lookup };
		return () => skippedDialog.show(skipped, names);
	}

	function tell(last: Application) {
		const result = applicationResult(last);
		if (last.status === 'failed') {
			toast.error(m.rule_apply_failed(), { description: last.error ?? result });
		} else if (last.skipped.length > 0) {
			toast.warning(m.rule_apply_done(), {
				description: result,
				action: { label: m.bulk_details(), onClick: detailsOf(last) }
			});
		} else {
			toast.success(m.rule_apply_done(), { description: result });
		}
	}

	function choose(item: PreviewItem, on: boolean) {
		(hasConflict(item) ? accepted : chosen).turn(item.document_id, on);
	}

	/** Every document of a group without a conflict, or none of them. */
	function chooseGroup(members: readonly PreviewItem[], on: boolean) {
		for (const item of members) chosen.turn(item.document_id, on);
	}

	function fold(key: string) {
		if (folded.has(key)) folded.delete(key);
		else folded.add(key);
	}

	function chooseAll(on: boolean) {
		if (on) {
			// As many as one application takes.
			let room = limit === null ? Infinity : limit - count;
			for (const item of plain) {
				if (chosen.has(item.document_id)) continue;
				if (room <= 0) break;
				chosen.add(item.document_id);
				room -= 1;
			}
		} else {
			chosen.clear();
			accepted.clear();
		}
	}
</script>

<svelte:head>
	<title
		>{rule ? m.rule_apply_title({ name: rule.name }) : m.rule_apply_generic()} · {m.app_name()}</title
	>
</svelte:head>

{#snippet switcher()}
	<RuleSwitch
		name={rule?.name ?? ''}
		enabled={rule?.enabled ?? false}
		{busy}
		onswitch={(enabled) => void switchOne(enabled)}
	/>
{/snippet}

{#snippet bar()}
	<RuleApplyBar
		chosen={count}
		{allChosen}
		{lookedAt}
		{total}
		loaded={items.length}
		conflicts={items.length - plain.length}
		{limit}
		loading={loadingAll}
		{complete}
		offerSwitchOn={changeable && rule?.enabled === false}
		{busy}
		{application}
		{waiting}
		rule={id}
		onchoose={chooseAll}
		onstop={() => (loadingAll = false)}
		onmore={() => void all()}
		onapply={(switchOn) => void apply(switchOn)}
		ondetails={(finished) => detailsOf(finished)()}
	/>
{/snippet}

<div class="flex flex-col gap-6">
	<PageHeader
		title={rule ? m.rule_apply_title({ name: rule.name }) : m.rule_apply_generic()}
		back={{
			href: rule ? ruleHref(id) : PAGES.rules,
			label: rule?.name ?? m.nav_rules()
		}}
		actions={changeable ? switcher : undefined}
		subtitle={rule?.triggers.includes('date')
			? `${saved ? m.rule_saved_hint() : m.rule_apply_hint()} ${m.rule_apply_dates_hint()}`
			: saved
				? m.rule_saved_hint()
				: m.rule_apply_hint()}
	/>

	<PanelState {problem} loading={!rule} onretry={loader.onretry} />
	{#if rule && !loader.final}
		{#if showBar && !phone.current}{@render bar()}{/if}

		{#if items.length > 0}
			<div
				class={cn('flex flex-col gap-4', application && 'opacity-50')}
				inert={application !== null}
			>
				{#each groups as group (group.key)}
					{const open = $derived(!folded.has(group.key))}
					{const choosable = $derived(group.items.filter((item) => !hasConflict(item)))}
					<DryRunGroup
						count={bulkDocuments(group.items.length)}
						conflict={group.conflict}
						{open}
						onfold={() => fold(group.key)}
					>
						{#snippet lead()}
							<ChoiceBox
								aria-label={m.rule_group_choose({
									documents: bulkDocuments(group.items.length)
								})}
								checked={choosable.every((item) => chosen.has(item.document_id))}
								onchange={(event) => chooseGroup(choosable, event.currentTarget.checked)}
							/>
						{/snippet}
						{#snippet head()}
							{#each group.shared as effect, index (index)}
								<RuleEffectChange
									field={effect.field}
									old={'old' in effect ? effect.old : undefined}
									next={effect.new}
									{lookup}
								/>
							{/each}
							{#if group.conflict}
								<Badge variant="yellow">{m.rule_conflict()}</Badge>
								{#if group.conflicts.length > 0}
									<div class="text-sm text-muted-foreground">
										<RuleEffects effects={[]} notes={group.conflicts} {lookup} />
									</div>
								{/if}
							{/if}
						{/snippet}
						{#each group.items as item (item.document_id)}
							{const conflict = $derived(hasConflict(item))}
							{const picked = $derived((conflict ? accepted : chosen).has(item.document_id))}
							{const own = $derived(ownEffects(item, group))}
							{const contact = $derived(
								lookup?.contacts.find((entry) => entry.id === item.contact_id)
							)}
							{const kind = $derived(
								lookup?.documentTypes.find((entry) => entry.id === item.document_type_id)
							)}
							<li class={cn('flex items-start gap-3 px-4 py-2.5', picked && 'bg-panel')}>
								{#if !conflict}
									<ChoiceBox
										class="mt-4"
										aria-label={m.rule_select_document({ title: item.title })}
										checked={picked}
										onchange={(event) => choose(item, event.currentTarget.checked)}
									/>
								{/if}
								<DocumentThumb
									id={item.document_id}
									pages={item.page_count}
									class="h-12 w-9 shrink-0 rounded-md border"
								/>
								<div class="flex min-w-0 flex-1 flex-col gap-1 text-sm">
									<!-- The title opens the Beam: where the rule's text conditions hit. -->
									<BeamTitle
										title={item.title}
										class="max-w-full text-base"
										onview={() =>
											openBeam(
												items.map((entry) => entry.document_id),
												item.document_id,
												rule ? m.rule_apply_title({ name: rule.name }) : m.rule_apply_generic(),
												{ source: { kind: 'rule', rule: id } }
											)}
									/>
									<NamesLine
										parts={[
											{ name: contact?.name, groupIds: contact?.group_ids, avatar: contact },
											{ name: kind?.name, groupIds: kind?.group_ids, icon: kind?.icon }
										]}
										date={formatDate(dayOf(item))}
										tags={lookup?.tags ?? []}
										class="text-muted-foreground"
									/>
									{#if item.reached}
										<p class="text-muted-foreground">
											{m.rule_apply_reached({ day: formatDate(item.reached) })}
										</p>
									{/if}
									{#if own.length > 0 || item.notes.length > 0 || item.sends.length > 0 || item.sends_refused.length > 0}
										<div class="text-muted-foreground">
											<RuleEffects
												effects={own}
												notes={item.notes}
												sends={item.sends}
												refused={item.sends_refused}
												{lookup}
											/>
										</div>
									{/if}
									{#if item.outcome.chain.length > 0}
										<ul class="flex flex-col gap-0.5">
											{#each chainLines(item.outcome, rule?.name ?? '', lookup, session.user?.id) as line, index (index)}
												<li>{line}</li>
											{/each}
										</ul>
									{/if}
									{#if conflict}
										{#if group.conflicts.length === 0}
											<RuleEffects effects={[]} notes={item.conflicts} {lookup} />
										{/if}
										{#if item.accepted && (item.accepted.chain.length > 0 || item.accepted.space_id !== item.outcome.space_id)}
											<p class="font-medium">{m.rule_chain_accepted()}</p>
											<ul class="flex flex-col gap-0.5">
												{#each chainLines(item.accepted, rule?.name ?? '', lookup, session.user?.id) as line, index (index)}
													<li>{line}</li>
												{/each}
											</ul>
										{/if}
										<Choice
											checked={picked}
											onchange={(event) => choose(item, event.currentTarget.checked)}
											class="font-medium"
										>
											{m.rule_accept_conflict()}
										</Choice>
									{/if}
								</div>
							</li>
						{/each}
					</DryRunGroup>
				{/each}
			</div>
		{:else if complete}
			<EmptyNote>{m.rule_preview_nothing()}</EmptyNote>
		{/if}

		{#if previewError}
			<LoadProblem problem={previewError} onretry={() => void all()} />
		{:else if loading && items.length === 0}
			<Loading />
		{/if}

		{#if showBar && phone.current}{@render bar()}{/if}
	{/if}
</div>
