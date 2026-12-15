<script lang="ts">
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import DateInput from '#lib/components/DateInput.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { isIsoDay } from '#lib/dates.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { quoted } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { describeDate } from '#lib/rules/describe.ts';
	import { dateFromApi } from '#lib/rules/model.ts';
	import {
		isDue,
		isExpired,
		resubmissionBy,
		resubmissionRuleHref,
		retentionDay,
		retentionOrigin,
		sourceName,
		weekdayDate,
		type ResubmissionState,
		type RetentionState
	} from '#lib/resubmission.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';

	type Document = components['schemas']['DocumentDetails'];
	type Source = components['schemas']['RetentionSourceOut'];

	// The resubmission and the retention date of a document, in its properties
	// (docs/use/documents.md, "Resubmission and retention"). Its editors see the resubmission
	// (readers never), set, change or remove it, and learn when no rule reacts to it, with
	// "Regel anlegen". Everyone sees the retention date with where it comes from and every period
	// that holds ("Woher", the latest wins); editors set it by hand, which holds over every
	// period, and reset it. Until the document is done the date waits for what then holds.
	let {
		document,
		lookup,
		editable,
		onchanged,
		states = null
	}: {
		document: Document;
		lookup: Lookup | null;
		/** The caller edits the document, out of the trash. */
		editable: boolean;
		/** After a change: the view reads the document anew. */
		onchanged: () => void;
		/** The two states as they stand, where the card is to read none (the style guide). */
		states?: { resubmission: ResubmissionState | null; retention: RetentionState } | null;
	} = $props();

	const uid = $props.id();
	let resubmission = $state<ResubmissionState | null>(null);
	let retention = $state<RetentionState | null>(null);
	let problem = $state<string | null>(null);
	let resubmitting = $state(false);
	let keeping = $state(false);
	let keptForGood = $state(false);
	let until = $state('');
	let busy = $state(false);
	let card = $state<HTMLElement | null>(null);
	const today = $derived(serverDay.today());

	const begin = latest();
	async function load() {
		const current = begin();
		if (states) {
			problem = null;
			resubmission = states.resubmission;
			retention = states.retention;
			return;
		}
		const path = { params: { path: { id: document.id } } };
		problem = null;
		try {
			const [states, kept] = await Promise.all([
				editable
					? unwrap(api.GET('/api/v1/documents/{id}/resubmission', path))
					: Promise.resolve(null),
				unwrap(api.GET('/api/v1/documents/{id}/retention', path))
			]);
			if (!current()) return;
			resubmission = states;
			retention = kept;
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	// Read anew whenever the view reads the document, showing what it has meanwhile; the answer
	// of an earlier read that comes late is dropped.
	$effect(() => {
		void document;
		untrack(() => void load());
	});

	async function changed() {
		await load();
		onchanged();
	}

	async function resubmit(day: string, note: string) {
		await unwrap(
			api.PUT('/api/v1/documents/{id}/resubmission', {
				params: { path: { id: document.id } },
				body: { day, note }
			})
		);
		toast.success(m.resubmitted_one({ title: quoted(document.title), day: weekdayDate(day) }));
		await changed();
	}

	// "Entfernen" and "Zurücksetzen" go with what they remove: the focus goes to the card.
	async function act(call: () => Promise<unknown>) {
		busy = true;
		try {
			await call();
			await changed();
			card?.focus();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	const removeResubmission = () =>
		act(() =>
			unwrap(
				api.DELETE('/api/v1/documents/{id}/resubmission', {
					params: { path: { id: document.id } }
				})
			)
		);

	const resetRetention = () =>
		act(() =>
			unwrap(
				api.DELETE('/api/v1/documents/{id}/retention', { params: { path: { id: document.id } } })
			)
		);

	function startKeeping() {
		const current = retention?.retention ?? null;
		keptForGood = current?.kept_for_good ?? false;
		until = current?.until ?? '';
		keeping = true;
	}

	async function keep() {
		await unwrap(
			api.PUT('/api/v1/documents/{id}/retention', {
				params: { path: { id: document.id } },
				body: keptForGood ? { never: true } : { until }
			})
		);
		await changed();
	}

	const current = $derived(resubmission?.resubmission ?? null);
	const kept = $derived(retention?.retention ?? null);
	const manual = $derived(kept?.origin === 'manual');
	/** The source whose day holds: the one the date comes from, none where a person set it. */
	function holds(source: Source): boolean {
		return (
			!manual &&
			kept !== null &&
			source.origin === kept.origin &&
			source.source_id === kept.source_id
		);
	}
	function sourceDay(source: Source): string {
		if (source.kept_for_good) return m.retention_for_good();
		return source.until ? retentionDay(source) : m.retention_no_base();
	}
	function sourcePeriod(source: Source): string {
		return 'never' in source.period
			? m.retention_never()
			: describeDate(dateFromApi(source.period), lookup);
	}
	const ruleHref = $derived(resubmissionRuleHref(document.space_id));
	/** An action beside a value, outside running text: a finger's 44 px on a phone, 24 px wider. */
	const INLINE = 'min-h-6 max-sm:min-h-11 max-sm:min-w-11';
</script>

<Card.Root
	bind:ref={card}
	as="section"
	size="row"
	tabindex={-1}
	aria-labelledby="{uid}-title"
	class="flex flex-col gap-3"
>
	<SectionTitle size="card" id="{uid}-title">{m.keeping_title()}</SectionTitle>
	{#if problem}
		<LoadProblem {problem} onretry={load} />
	{:else if !retention}
		<Loading class="text-sm" />
	{:else}
		<dl class="grid gap-x-6 gap-y-4 text-sm sm:grid-cols-[10rem_minmax(0,1fr)]">
			{#if editable && resubmission}
				<dt class="font-medium">{m.rule_field_resubmission()}</dt>
				<dd class="flex flex-col gap-1">
					{#if current}
						<div class="flex flex-wrap items-center gap-x-2 gap-y-1">
							<span class="font-medium">{weekdayDate(current.day)}</span>
							{#if isDue(current, today)}
								<Badge variant="yellow" size="sm">{m.resubmission_due()}</Badge>
							{/if}
							<Button
								variant="link"
								size="inline"
								class={INLINE}
								aria-label={m.keeping_change_resubmission()}
								onclick={() => (resubmitting = true)}
							>
								{m.keeping_change()}
							</Button>
							<Button
								variant="link"
								size="inline"
								class={INLINE}
								{busy}
								onclick={removeResubmission}
							>
								{m.keeping_remove()}
							</Button>
						</div>
						{#if current.note}<p class="whitespace-pre-line">{current.note}</p>{/if}
						<p class="text-meta text-muted-foreground">{resubmissionBy(current, lookup)}</p>
					{:else}
						<div class="flex flex-wrap items-center gap-x-2">
							<span class="text-muted-foreground">–</span>
							<Button
								variant="link"
								size="inline"
								class={INLINE}
								onclick={() => (resubmitting = true)}
							>
								{m.document_resubmit()}
							</Button>
						</div>
					{/if}
					{#if current && resubmission.rules.length === 0}
						<p class="text-meta text-muted-foreground">
							{m.resubmission_no_rule_short()}
							<a href={ruleHref} class="font-medium text-brand underline-offset-4 hover:underline">
								{m.resubmit_create_rule()}
							</a>
						</p>
					{/if}
				</dd>
			{/if}
			<dt class="font-medium">{m.rule_field_retention()}</dt>
			<dd class="flex flex-col gap-1">
				<div class="flex flex-wrap items-center gap-x-2 gap-y-1">
					{#if kept}
						<span class="font-medium">{retentionDay(kept)}</span>
						<span class="text-muted-foreground">{retentionOrigin(kept, lookup)}</span>
						{#if isExpired(kept, today)}
							<Badge variant="red" size="sm">{m.status_expired()}</Badge>
						{/if}
					{:else if retention.done}
						<span class="text-muted-foreground">{m.retention_none()}</span>
					{:else}
						<span class="text-muted-foreground">{m.retention_pending()}</span>
					{/if}
					{#if editable}
						<Button
							variant="link"
							size="inline"
							class={INLINE}
							aria-label={m.keeping_change_retention()}
							onclick={startKeeping}
						>
							{m.keeping_change()}
						</Button>
						{#if manual}
							<Button variant="link" size="inline" class={INLINE} {busy} onclick={resetRetention}>
								{m.retention_reset()}
							</Button>
						{/if}
					{/if}
				</div>
				{#if !retention.done}
					<p class="text-meta text-muted-foreground">{m.retention_pending_hint()}</p>
				{/if}
				{#if retention.sources.length > 0}
					<div class="mt-2 flex flex-col gap-1.5 rounded-lg border bg-muted/40 p-2.5">
						<span class="text-meta font-medium">{m.retention_sources()}</span>
						<ul class="flex flex-col gap-1.5">
							{#each retention.sources as source (`${source.origin}:${source.source_id}`)}
								<li class="flex flex-wrap items-baseline gap-x-2">
									<span class={holds(source) ? 'font-semibold' : undefined}>
										{sourceName(source.origin, source.source_id, lookup)}
									</span>
									<span class="text-meta text-muted-foreground">{sourcePeriod(source)}</span>
									<span class="ml-auto tabular-nums">{sourceDay(source)}</span>
									{#if holds(source)}
										<Badge variant="outline" size="sm">{m.retention_holds()}</Badge>
									{/if}
								</li>
							{/each}
						</ul>
					</div>
				{/if}
			</dd>
		</dl>
	{/if}
</Card.Root>

{#if editable}
	<ResubmitDialog
		bind:open={resubmitting}
		title={m.document_resubmit()}
		submitLabel={m.document_resubmit()}
		note={current?.note ?? ''}
		rules={resubmission?.rules ?? null}
		{ruleHref}
		action={resubmit}
	/>

	<FormDialog
		bind:open={keeping}
		title={m.rule_field_retention()}
		submitLabel={m.keeping_apply()}
		disabled={!keptForGood && !isIsoDay(until)}
		action={keep}
	>
		<Field.Field>
			<span id="{uid}-kind" class="text-sm font-medium">{m.retention_kind()}</span>
			<Segmented
				value={keptForGood ? 'never' : 'date'}
				options={[
					{ value: 'date', label: m.retention_kind_date() },
					{ value: 'never', label: m.retention_for_good_label() }
				]}
				labelledby="{uid}-kind"
				onchange={(value) => (keptForGood = value === 'never')}
			/>
			{#if !keptForGood}
				<DateInput
					label={m.rule_field_retention()}
					value={until}
					onchange={(value) => (until = value)}
					class="w-fit"
				/>
			{/if}
		</Field.Field>
		<p class="text-sm text-muted-foreground">{m.retention_manual_hint()}</p>
	</FormDialog>
{/if}
