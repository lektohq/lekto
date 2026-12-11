<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { BASE } from '#lib/base.ts';
	import { ChannelPage } from '#lib/channel-page.svelte.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import InfoTip from '#lib/components/InfoTip.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import ChannelHead from '#lib/components/system/ChannelHead.svelte';
	import ChannelLogBar from '#lib/components/system/ChannelLogBar.svelte';
	import MailboxDialog from '#lib/components/system/MailboxDialog.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { formatMoment, formatNumber } from '#lib/i18n.ts';
	import {
		failedSteps,
		noteOf,
		stepsDone,
		takenText,
		VIEW_LABELS,
		VIEW_OUTCOMES,
		VIEW_TONE,
		viewCount,
		viewOf,
		VIEWS,
		waitingText,
		type MailItem,
		type MailSummary,
		type MailView
	} from '#lib/mail-log.ts';
	import { cautions, folderLabel, statusOf, summaryOf, type Mailbox } from '#lib/mailboxes.ts';
	import { rememberedPageSize } from '#lib/page-size.ts';
	import LogCard from '#lib/components/LogCard.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// The page of a mailbox, built as the page of a webhook: its head with the state of its
	// fetches, "Bearbeiten" (the dialog), "Jetzt abrufen" and delete; a note when mails without a
	// rule now match a rule (they come at the next fetch); then its log, a table with pages: what
	// became of each mail it fetched, by outcome and by rule, with the documents it made and the
	// steps on the server. The end of each fetch of it shows at once (`mailbox.fetched`).
	const id = $derived(page.params.id ?? '');
	const mailbox = new ChannelPage<Mailbox, MailItem, MailSummary, MailView>({
		id: () => id,
		allView: 'all',
		pageSize: rememberedPageSize('mails'),
		load: (wanted) =>
			unwrap(api.GET('/api/v1/mailboxes/{id}', { params: { path: { id: wanted } } })),
		loadLog: async (wanted, { view, rule, offset, limit }) => {
			const path = { id: wanted };
			const rule_id = rule || undefined;
			const [found, summary] = await Promise.all([
				unwrap(
					api.GET('/api/v1/mailboxes/{id}/mails', {
						params: { path, query: { outcome: VIEW_OUTCOMES[view], rule_id, offset, limit } }
					})
				),
				unwrap(
					api.GET('/api/v1/mailboxes/{id}/mails/summary', { params: { path, query: { rule_id } } })
				)
			]);
			return { items: found.items, total: found.total, summary };
		},
		run: (wanted) =>
			unwrap(api.POST('/api/v1/mailboxes/{id}/fetch', { params: { path: { id: wanted } } })),
		remove: (wanted) =>
			unwrap(api.DELETE('/api/v1/mailboxes/{id}', { params: { path: { id: wanted } } })),
		ended: { type: 'mailbox.fetched', channel: (event) => event.mailbox_id },
		back: `${BASE}/system?tab=intake`,
		notFound: m.mailbox_not_found,
		queued: m.mailbox_fetch_queued,
		deleted: m.mailbox_deleted
	});
	const mails = mailbox.log.pager;
	const summary = $derived(mailbox.summary);

	const head = $derived(
		mailbox.channel && {
			enabled: mailbox.channel.enabled,
			status: statusOf(mailbox.channel),
			summary: summaryOf(mailbox.channel),
			error: mailbox.channel.status.error,
			cautions: cautions(mailbox.channel)
		}
	);

	const views = $derived(
		VIEWS.map((value) => ({
			value,
			label: VIEW_LABELS[value](),
			count: summary ? formatNumber(viewCount(summary, value)) : undefined
		}))
	);
	const waiting = $derived(summary ? waitingText(summary) : '');
	const NUMBER = 'text-right tabular-nums';

	function documents(item: MailItem) {
		const ids = item.documents.map((document) => document.id);
		openBeam(ids, ids[0], item.subject || m.mail_rule_no_subject());
	}
</script>

<svelte:head>
	<title>{mailbox.channel?.name ?? m.mailbox_short()} · {m.app_name()}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<ChannelHead
		title={mailbox.channel?.name ?? m.mailbox_short()}
		channel={head}
		runLabel={m.mailbox_fetch()}
		running={mailbox.running}
		deleteLabel={m.mailbox_delete_title({ name: mailbox.channel?.name ?? '' })}
		onrun={() => void mailbox.runNow()}
		onedit={() => (mailbox.editing = true)}
		ondelete={() => (mailbox.removing = true)}
	/>

	{#if mailbox.failure}
		<LoadProblem
			problem={mailbox.failure.text}
			onretry={mailbox.failure.final ? undefined : () => mailbox.open(id)}
		/>
	{:else if !mailbox.channel}
		<Loading />
	{/if}

	<ChannelLogBar
		{waiting}
		enabled={mailbox.channel?.enabled ?? false}
		runLabel={m.mailbox_fetch()}
		running={mailbox.running}
		onrun={() => void mailbox.runNow()}
		view={mailbox.view}
		{views}
		onview={(next) => mailbox.show(next as MailView)}
		rules={mailbox.channel && summary ? summary.rules : null}
		rule={mailbox.rule}
		onrule={(next) => mailbox.chooseRule(next)}
	/>

	{#if mailbox.channel}
		<LogCard
			id="mailbox-log"
			title={m.mailbox_log()}
			pager={mails}
			filtered={mailbox.filtered}
			none={m.mailbox_mails_none()}
			noneChosen={m.mailbox_mails_none_chosen()}
			table="mails"
			tableClass="min-w-[900px] text-meta"
		>
			{#snippet tip()}
				<!-- The tip names how many the log keeps; shown once the summary is there. -->
				{#if summary}
					<InfoTip label={m.hint_about({ name: m.mailbox_log() })} size="sm" class="w-80">
						<p>{m.mailbox_log_info({ kept: formatNumber(summary.kept) })}</p>
					</InfoTip>
				{/if}
			{/snippet}
			{#snippet head()}
				<Table.Head class="pl-0">{m.mailbox_col_fetched()}</Table.Head>
				<Table.Head>{m.mailbox_col_mail()}</Table.Head>
				<Table.Head>{m.mailbox_col_folder()}</Table.Head>
				<Table.Head>{m.mailbox_col_result()}</Table.Head>
				<Table.Head class={NUMBER}>{m.mailbox_col_documents()}</Table.Head>
				<Table.Head class="pr-0">{m.mailbox_col_server()}</Table.Head>
			{/snippet}
			{#snippet row(item)}
				{@const shown = viewOf(item.outcome)}
				{@const taken = takenText(item)}
				{@const note = noteOf(item)}
				<Table.Row class="align-top">
					<Table.Cell class="pl-0 text-muted-foreground tabular-nums">
						{formatMoment(item.fetched_at, 'short')}
					</Table.Cell>
					<Table.Cell class="max-w-[18rem] whitespace-normal">
						{#if item.forgotten}
							<span class="text-muted-foreground">{m.mailbox_forgotten()}</span>
						{:else}
							<span class="block truncate font-medium">
								{item.subject || m.mail_rule_no_subject()}
							</span>
							<span class="block truncate text-xs text-muted-foreground">{item.sender}</span>
						{/if}
					</Table.Cell>
					<Table.Cell>{folderLabel(item.folder)}</Table.Cell>
					<Table.Cell class="whitespace-normal">
						{#if shown !== 'all'}
							<Badge variant={VIEW_TONE[shown]}>{VIEW_LABELS[shown]()}</Badge>
						{/if}
						{#if taken}
							<span class="block text-xs text-muted-foreground">{taken}</span>
						{/if}
						{#if note}
							<span
								class={cn(
									'block text-xs',
									item.next_rule ? 'text-lane-yellow-foreground' : 'text-muted-foreground'
								)}
							>
								{note}
							</span>
						{/if}
					</Table.Cell>
					<Table.Cell class={NUMBER}>
						{#if item.documents.length}
							<button
								type="button"
								class={cn(buttonVariants({ variant: 'link', size: 'inline' }))}
								aria-label={m.mailbox_documents_open({
									subject: item.subject || m.mail_rule_no_subject()
								})}
								onclick={() => documents(item)}
							>
								{formatNumber(item.documents.length)}
							</button>
						{:else}
							<span class="text-muted-foreground">–</span>
						{/if}
						{#if item.documents_hidden}
							<span class="block text-xs text-muted-foreground">
								{m.mailbox_hidden_documents({ count: formatNumber(item.documents_hidden) })}
							</span>
						{/if}
					</Table.Cell>
					<Table.Cell class="pr-0 whitespace-normal">
						{#if item.steps.length}
							{stepsDone(item)}
							{#each failedSteps(item) as failed (failed)}
								<span class="block text-xs text-lane-yellow-foreground">{failed}</span>
							{/each}
						{:else}
							<span class="text-muted-foreground">–</span>
						{/if}
					</Table.Cell>
				</Table.Row>
			{/snippet}
		</LogCard>
	{/if}
</div>

<MailboxDialog
	bind:open={mailbox.editing}
	mailbox={mailbox.channel}
	onsaved={() => mailbox.saved()}
	ondeleted={() => mailbox.deleted()}
/>
<ConfirmDialog
	bind:open={mailbox.removing}
	title={m.mailbox_delete_title({ name: mailbox.channel?.name ?? '' })}
	description={m.mailbox_delete_description()}
	confirmLabel={m.delete_title()}
	onconfirm={() => mailbox.remove()}
/>
