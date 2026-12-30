<script lang="ts">
	import { PAGES, webhookEditHref } from '#lib/addresses.ts';
	import { reasonText } from '#lib/reasons.ts';
	import KeyRound from '@lucide/svelte/icons/key-round';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Send from '@lucide/svelte/icons/send';
	import { toast } from 'svelte-sonner';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { ChannelPage } from '#lib/channel-page.svelte.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import SecretDialog from '#lib/components/SecretDialog.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import { switchWebhook } from '#lib/rules/switch.ts';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import { formatDate, formatNumber, formatMoment, quoted } from '#lib/i18n.ts';
	import { rememberedPageSize } from '#lib/page-size.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import LogCard from '#lib/components/LogCard.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';
	import { eventLabel, failingText, sendTest, switchedOffFailing } from '#lib/webhooks.ts';
	import { TONE_TEXT, type Tone } from '#lib/tones.ts';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import WebhookMarks from '#lib/components/WebhookMarks.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import Loading from '#lib/components/Loading.svelte';

	type Outcome = components['schemas']['DeliveryOutcome'];
	type Summary = components['schemas']['DeliverySummaryOut'];
	type View = 'all' | 'problems' | 'delivered';

	// The page of a webhook: what it is, with the way to its editor, and its deliveries as a
	// table with pages: all of them, the problems (another
	// attempt follows, given up, not sent) or the delivered ones, of one event if chosen, each
	// with its document as far as the viewer may read it.
	const id = $derived(page.params.id ?? '');
	let renewing = $state(false);
	// The question goes with the webhook it was asked about.
	onChange(
		() => id,
		() => (renewing = false)
	);
	// The new secret to show once, with the webhook it is for: the page may show another by then;
	// `oldUntil`: until when the old one still signs beside it.
	let secret = $state<{
		webhook: string;
		value: string | null;
		oldUntil: string | null;
	} | null>(null);
	let busy = $state(false);
	let switching = $state(false);

	const OUTCOMES: Record<View, Outcome[] | undefined> = {
		all: undefined,
		problems: ['retrying', 'gave_up', 'dropped'],
		delivered: ['delivered']
	};
	const VIEW_LABELS: Record<View, () => string> = {
		all: m.delivery_view_all,
		problems: m.delivery_view_problems,
		delivered: m.delivery_view_delivered
	};

	function counted(found: Summary, shown: View): number {
		const problems = found.retrying + found.gave_up + found.dropped;
		if (shown === 'problems') return problems;
		if (shown === 'delivered') return found.delivered;
		return problems + found.delivered;
	}

	const hook = new ChannelPage({
		id: () => id,
		views: VIEW_LABELS,
		count: counted,
		pageSize: rememberedPageSize('deliveries'),
		load: (wanted) =>
			unwrap(api.GET('/api/v1/webhooks/{id}', { params: { path: { id: wanted } } })),
		loadItems: (wanted, { view, filter, offset, limit }) =>
			unwrap(
				api.GET('/api/v1/webhooks/{id}/deliveries', {
					params: {
						path: { id: wanted },
						query: { outcome: OUTCOMES[view], event_type: filter, offset, limit }
					}
				})
			),
		loadSummary: (wanted, filter) =>
			unwrap(
				api.GET('/api/v1/webhooks/{id}/deliveries/summary', {
					params: { path: { id: wanted }, query: { event_type: filter } }
				})
			),
		remove: (wanted) =>
			unwrap(api.DELETE('/api/v1/webhooks/{id}', { params: { path: { id: wanted } } })),
		notFound: m.webhook_not_found,
		deleted: m.webhook_deleted,
		back: PAGES.webhooks
	});
	const webhook = $derived(hook.channel);
	/** `moment` while it is still to come. */
	const ahead = (moment: string | null | undefined, now: number) =>
		moment && Date.parse(moment) > now ? moment : null;
	// Until when the webhook's old secret signs beside the new one; null once that ended, also
	// while the page stays open.
	let now = $state(Date.now());
	const oldSecretUntil = $derived(ahead(webhook?.previous_secret_valid_until, now));
	$effect(() => {
		if (!oldSecretUntil) return;
		const end = setTimeout(() => (now = Date.now()), Date.parse(oldSecretUntil) - Date.now());
		return () => clearTimeout(end);
	});
	const deliveries = hook.log.pager;
	const summary = $derived(hook.summary);

	const eventOptions = $derived([
		{ value: '', label: m.webhook_events_all() },
		...[...new Set([...(summary?.event_types ?? []), ...(hook.filter ? [hook.filter] : [])])].map(
			(type) => ({ value: type, label: eventLabel(type) })
		)
	]);
	const keptSince = $derived(
		summary ? formatDate(summary.kept_since, { dateStyle: 'medium' }) : ''
	);
	const NUMBER = 'text-right tabular-nums';

	async function switchThis(active: boolean) {
		if (!webhook) return;
		switching = true;
		const changed = await switchWebhook(webhook.id, active);
		if (changed?.id === id) hook.take(changed);
		switching = false;
	}

	async function test() {
		busy = true;
		try {
			await sendTest(id);
			await deliveries.go(1);
		} finally {
			busy = false;
		}
	}

	const here = stillHere();
	async function renew() {
		if (!webhook) return;
		const { id: asked, name } = webhook;
		const still = here();
		const renewed = await unwrap(
			api.POST('/api/v1/webhooks/{id}/secret', { params: { path: { id: asked } } })
		);
		// The new secret stands on this page alone.
		if (!still()) {
			toast.warning(m.webhook_renewed(), {
				description: m.webhook_secret_unseen({ names: quoted(name) })
			});
			return;
		}
		secret = {
			webhook: name,
			value: renewed.secret,
			oldUntil: ahead(renewed.previous_secret_valid_until, Date.now())
		};
		await hook.load(asked);
	}

	const OUTCOME_TONE: Record<Outcome, Tone> = {
		delivered: 'green',
		retrying: 'yellow',
		gave_up: 'red',
		dropped: 'muted'
	};

	const outcomeLabel: Record<Outcome, () => string> = {
		delivered: m.delivery_delivered,
		retrying: m.delivery_retrying,
		gave_up: m.delivery_gave_up,
		dropped: m.delivery_dropped
	};
</script>

<svelte:head><title>{webhook?.name ?? m.webhook_generic()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader
		title={webhook?.name ?? m.webhook_generic()}
		back={{ href: PAGES.webhooks, label: m.nav_webhooks() }}
	>
		{#snippet actions()}
			<!-- Whoever sees a webhook may do all of this: the API shows it to its owner and admins. -->
			{#if webhook}
				<Switch
					bind:checked={() => webhook?.active ?? false, switchThis}
					disabled={switching}
					aria-label={webhook.active
						? m.webhook_switch_off({ name: webhook.name })
						: m.webhook_switch_on({ name: webhook.name })}
				/>
				<a href={webhookEditHref(webhook.id)} class={cn(buttonVariants({ variant: 'outline' }))}>
					<Pencil aria-hidden="true" />
					{m.edit_do()}
				</a>
				<Button variant="outline" {busy} onclick={test}>
					<Send aria-hidden="true" />
					{m.webhook_test()}
				</Button>
				{#if webhook.signed}
					<IconButton
						label={m.webhook_renew({ name: webhook.name })}
						onclick={() => (renewing = true)}
					>
						<KeyRound aria-hidden="true" />
					</IconButton>
				{/if}
				<IconButton
					label={m.webhook_delete({ name: webhook.name })}
					onclick={() => (hook.removing = true)}
				>
					<Trash2 aria-hidden="true" />
				</IconButton>
			{/if}
		{/snippet}
		{#snippet below()}
			{#if webhook}
				{#if !webhook.signed || webhook.model_call}
					<span class="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
						<WebhookMarks {webhook} />
					</span>
				{/if}
				<span class="font-mono text-sm break-all text-muted-foreground">{webhook.url}</span>
				{#if oldSecretUntil}
					<span class="text-sm text-muted-foreground">
						{m.webhook_old_secret_until({ time: formatMoment(oldSecretUntil) })}
					</span>
				{/if}
				{#if switchedOffFailing(webhook)}
					<span class="text-sm text-destructive">
						{failingText(webhook.failed_streak)}
					</span>
				{/if}
			{/if}
		{/snippet}
	</PageHeader>

	{#if hook.failure}
		<LoadProblem
			problem={hook.failure.text}
			onretry={hook.failure.final ? undefined : () => hook.retry()}
		/>
	{/if}
	{#if !webhook && !hook.failure}<Loading />{/if}

	{#if webhook && summary && summary.event_types.length > 0}
		<div class="flex flex-wrap items-center justify-between gap-3">
			<Segmented
				label={m.webhook_log()}
				value={hook.view}
				onchange={(next) => hook.show(next)}
				options={hook.views}
			/>
			<Select
				aria-label={m.delivery_event()}
				class="w-auto min-w-56"
				value={hook.filter}
				onchange={(next) => hook.filterBy(next)}
				options={eventOptions}
			/>
		</div>
	{/if}

	{#if webhook}
		<LogCard
			id="webhook-deliveries"
			title={m.webhook_log()}
			pager={deliveries}
			filtered={hook.filtered}
			none={m.delivery_none()}
			noneChosen={m.delivery_none_chosen()}
			table="deliveries"
			tableClass="min-w-[760px] text-meta"
		>
			{#snippet aside()}
				{#if keptSince}
					<span class="text-meta text-muted-foreground">
						{m.delivery_kept_since({ date: keptSince })}
					</span>
				{/if}
			{/snippet}
			{#snippet head()}
				<Table.Head class="pl-0">{m.delivery_time()}</Table.Head>
				<Table.Head>{m.delivery_event()}</Table.Head>
				<Table.Head>{m.jobs_col_document()}</Table.Head>
				<Table.Head>{m.log_outcome()}</Table.Head>
				<Table.Head class={NUMBER}>{m.delivery_status()}</Table.Head>
				<Table.Head class={cn(NUMBER, 'pr-0')}>{m.log_duration()}</Table.Head>
			{/snippet}
			{#snippet row(delivery)}
				<Table.Row class={cn(delivery.error && 'border-b-0')}>
					<Table.Cell class="pl-0 text-muted-foreground tabular-nums">
						{formatMoment(delivery.started_at, 'short', true)}
					</Table.Cell>
					<Table.Cell>
						<span class="font-medium">{eventLabel(delivery.event_type)}</span>
						{#if delivery.attempt > 1}
							<span class="block text-xs text-muted-foreground">
								{m.delivery_attempt({ attempt: delivery.attempt })}
							</span>
						{/if}
					</Table.Cell>
					<Table.Cell class="max-w-[20rem] truncate">
						{#if delivery.document}
							{const shown = $derived(delivery.document)}
							<BeamTitle
								title={shown.title}
								class="max-w-full"
								onview={() =>
									openBeam(
										deliveries.items.flatMap((each) => (each.document ? [each.document.id] : [])),
										shown.id,
										m.webhook_log()
									)}
							/>
						{:else if delivery.document_hidden}
							<span class="text-muted-foreground italic">{m.jobs_hidden_document()}</span>
						{:else}
							<span class="text-muted-foreground">–</span>
						{/if}
					</Table.Cell>
					<Table.Cell>
						<Badge variant={OUTCOME_TONE[delivery.outcome]}>
							{outcomeLabel[delivery.outcome]()}
						</Badge>
						{#if delivery.next_attempt_at}
							<span class="block text-xs text-muted-foreground">
								{m.delivery_next({
									time: formatMoment(delivery.next_attempt_at, 'short')
								})}
							</span>
						{/if}
					</Table.Cell>
					<Table.Cell class={NUMBER}>{delivery.status_code ?? '–'}</Table.Cell>
					<Table.Cell class={cn(NUMBER, 'pr-0 text-muted-foreground')}>
						{m.delivery_duration({ ms: formatNumber(delivery.duration_ms) })}
					</Table.Cell>
				</Table.Row>
				{#if delivery.error}
					<Table.Row>
						<Table.Cell colspan={6} class="pt-0 pl-0 text-xs whitespace-normal {TONE_TEXT.red}">
							{delivery.reason ? reasonText(delivery.reason) : delivery.error}
						</Table.Cell>
					</Table.Row>
				{/if}
			{/snippet}
		</LogCard>
	{/if}
</div>

<ConfirmDialog
	bind:open={hook.removing}
	title={m.webhook_delete({ name: webhook?.name ?? '' })}
	description={m.webhook_delete_confirm()}
	confirmLabel={m.delete_title()}
	onconfirm={() => hook.remove()}
/>
<ConfirmDialog
	bind:open={renewing}
	title={m.webhook_renew({ name: webhook?.name ?? '' })}
	description={m.webhook_renew_confirm()}
	confirmLabel={m.webhook_renew_do()}
	destructive={false}
	onconfirm={renew}
/>
<SecretDialog
	secret={secret?.value ?? null}
	title={m.webhook_secret_title({ name: secret?.webhook ?? '' })}
	description={m.webhook_secret_hint()}
	onclose={() => (secret = null)}
>
	{#snippet extra()}
		{#if secret?.oldUntil}
			<p class="text-sm text-muted-foreground">
				{m.webhook_old_secret_until({ time: formatMoment(secret.oldUntil) })}
			</p>
		{/if}
	{/snippet}
</SecretDialog>
