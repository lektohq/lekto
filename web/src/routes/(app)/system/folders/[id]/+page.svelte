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
	import LogCard from '#lib/components/LogCard.svelte';
	import ChannelHead from '#lib/components/system/ChannelHead.svelte';
	import ChannelLogBar from '#lib/components/system/ChannelLogBar.svelte';
	import FolderDialog from '#lib/components/system/FolderDialog.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import {
		noteOf,
		takenText,
		VIEW_LABELS,
		VIEW_OUTCOMES,
		VIEW_TONE,
		viewCount,
		VIEWS,
		waitingText,
		wentText,
		type FolderFile,
		type FolderSummary,
		type FolderView
	} from '#lib/folder-log.ts';
	import { formatMoment, formatNumber } from '#lib/i18n.ts';
	import { cautions, statusOf, summaryOf, type IntakeFolder } from '#lib/intake-folders.ts';
	import { rememberedPageSize } from '#lib/page-size.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// The page of an intake folder, built as the page of a mailbox: its head with the state of
	// its runs, "Bearbeiten" (the dialog), "Jetzt einlesen" and delete; a note when files
	// without a rule now match a rule (they come at the next run); then its log, a table with
	// pages: what became of each file Lekto looked at, by outcome and by rule, with the document
	// it made and where the file went. The end of each run shows at once
	// (`intake_folder.scanned`).
	const id = $derived(page.params.id ?? '');
	const folder = new ChannelPage<IntakeFolder, FolderFile, FolderSummary, FolderView>({
		id: () => id,
		allView: 'all',
		pageSize: rememberedPageSize('files'),
		load: (wanted) =>
			unwrap(api.GET('/api/v1/intake-folders/{id}', { params: { path: { id: wanted } } })),
		loadLog: async (wanted, { view, rule, offset, limit }) => {
			const path = { id: wanted };
			const rule_id = rule || undefined;
			const [found, summary] = await Promise.all([
				unwrap(
					api.GET('/api/v1/intake-folders/{id}/files', {
						params: { path, query: { outcome: VIEW_OUTCOMES[view], rule_id, offset, limit } }
					})
				),
				unwrap(
					api.GET('/api/v1/intake-folders/{id}/files/summary', {
						params: { path, query: { rule_id } }
					})
				)
			]);
			return { items: found.items, total: found.total, summary };
		},
		run: (wanted) =>
			unwrap(api.POST('/api/v1/intake-folders/{id}/scan', { params: { path: { id: wanted } } })),
		remove: (wanted) =>
			unwrap(api.DELETE('/api/v1/intake-folders/{id}', { params: { path: { id: wanted } } })),
		ended: { type: 'intake_folder.scanned', channel: (event) => event.folder_id },
		back: `${BASE}/system?tab=intake`,
		notFound: m.folder_not_found,
		queued: m.folder_scan_queued,
		deleted: m.folder_deleted
	});
	const files = folder.log.pager;
	const summary = $derived(folder.summary);

	const head = $derived(
		folder.channel && {
			enabled: folder.channel.enabled,
			status: statusOf(folder.channel),
			summary: summaryOf(folder.channel),
			error: folder.channel.status.error,
			cautions: cautions(folder.channel)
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

	function document(item: FolderFile) {
		if (item.document) openBeam([item.document.id], item.document.id, item.filename);
	}
</script>

<svelte:head>
	<title>{folder.channel?.name ?? m.folder_short()} · {m.app_name()}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<ChannelHead
		title={folder.channel?.name ?? m.folder_short()}
		channel={head}
		runLabel={m.folder_scan()}
		running={folder.running}
		deleteLabel={m.folder_delete_title({ name: folder.channel?.name ?? '' })}
		onrun={() => void folder.runNow()}
		onedit={() => (folder.editing = true)}
		ondelete={() => (folder.removing = true)}
	/>

	{#if folder.failure}
		<LoadProblem
			problem={folder.failure.text}
			onretry={folder.failure.final ? undefined : () => folder.open(id)}
		/>
	{:else if !folder.channel}
		<Loading />
	{/if}

	<ChannelLogBar
		{waiting}
		enabled={folder.channel?.enabled ?? false}
		runLabel={m.folder_scan()}
		running={folder.running}
		onrun={() => void folder.runNow()}
		view={folder.view}
		{views}
		onview={(next) => folder.show(next as FolderView)}
		rules={folder.channel && summary ? summary.rules : null}
		rule={folder.rule}
		onrule={(next) => folder.chooseRule(next)}
	/>

	{#if folder.channel}
		<LogCard
			id="folder-log"
			title={m.mailbox_log()}
			pager={files}
			filtered={folder.filtered}
			none={m.folder_files_none()}
			noneChosen={m.folder_files_none_chosen()}
			table="files"
			tableClass="min-w-[820px] text-meta"
		>
			{#snippet tip()}
				<!-- The tip names how many the log keeps; shown once the summary is there. -->
				{#if summary}
					<InfoTip label={m.hint_about({ name: m.mailbox_log() })} size="sm" class="w-80">
						<p>{m.folder_log_info({ kept: formatNumber(summary.kept) })}</p>
					</InfoTip>
				{/if}
			{/snippet}
			{#snippet head()}
				<Table.Head class="pl-0">{m.folder_col_read()}</Table.Head>
				<Table.Head>{m.folder_col_file()}</Table.Head>
				<Table.Head>{m.mailbox_col_result()}</Table.Head>
				<Table.Head>{m.folder_col_document()}</Table.Head>
				<Table.Head class="pr-0">{m.folder_col_after()}</Table.Head>
			{/snippet}
			{#snippet row(item)}
				{@const taken = takenText(item)}
				{@const note = noteOf(item)}
				<Table.Row class="align-top">
					<Table.Cell class="pl-0 text-muted-foreground tabular-nums">
						{formatMoment(item.read_at, 'short')}
					</Table.Cell>
					<Table.Cell class="max-w-[20rem] whitespace-normal">
						<span class="block truncate font-medium">{item.filename}</span>
						{#if item.subfolder}
							<span class="block truncate font-mono text-xs text-muted-foreground">
								{item.subfolder}/
							</span>
						{/if}
					</Table.Cell>
					<Table.Cell class="whitespace-normal">
						<Badge variant={VIEW_TONE[item.outcome]}>
							{VIEW_LABELS[item.outcome]()}
						</Badge>
						{#if taken}
							<span class="block text-xs text-muted-foreground">{taken}</span>
						{/if}
						{#if note}
							<span
								class={cn(
									'block text-xs',
									item.next_rule || item.leaving
										? 'text-lane-yellow-foreground'
										: 'text-muted-foreground'
								)}
							>
								{note}
							</span>
						{/if}
					</Table.Cell>
					<Table.Cell class="whitespace-normal">
						{#if item.document && item.outcome === 'taken'}
							<button
								type="button"
								class={cn(buttonVariants({ variant: 'link', size: 'inline' }), 'text-left')}
								aria-label={m.folder_document_open({ name: item.filename })}
								onclick={() => document(item)}
							>
								{item.document.title}
							</button>
						{:else if item.document_hidden}
							<span class="text-xs text-muted-foreground">
								{m.folder_document_hidden()}
							</span>
						{:else}
							<span class="text-muted-foreground">–</span>
						{/if}
					</Table.Cell>
					<Table.Cell
						class={cn(
							'pr-0 whitespace-normal',
							item.leaving ? 'text-lane-yellow-foreground' : 'text-muted-foreground'
						)}
					>
						{wentText(item)}
					</Table.Cell>
				</Table.Row>
			{/snippet}
		</LogCard>
	{/if}
</div>

<FolderDialog
	bind:open={folder.editing}
	folder={folder.channel}
	onsaved={() => folder.saved()}
	ondeleted={() => folder.deleted()}
/>
<ConfirmDialog
	bind:open={folder.removing}
	title={m.folder_delete_title({ name: folder.channel?.name ?? '' })}
	description={m.folder_delete_description()}
	confirmLabel={m.delete_title()}
	onconfirm={() => folder.remove()}
/>
