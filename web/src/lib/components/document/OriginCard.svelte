<script lang="ts">
	import { flagLabel, importanceLabel } from '#lib/mail-traits.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import DetailList from '#lib/components/DetailList.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatMoment } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';

	type Origin = components['schemas']['OriginOut'];
	type MailOrigin = components['schemas']['MailOriginOut'];
	type FolderOrigin = components['schemas']['FolderOriginOut'];
	type Address = components['schemas']['AddressOut'];

	// Where the document came from: for one a mail brought, the
	// mailbox, the rule that took it (or the mailbox's fallback), sender, recipients, subject,
	// when it arrived and who forwarded it; for one from an intake folder, the folder, the rule
	// (or the folder's fallback), the subfolder, the file's name and when Lekto read it. The card
	// loads as the other cards do (a skeleton, then its rows; a load error on the card,
	// web/DESIGN.md "States"); a document whose origin Lekto did not keep shows none.
	let { documentId }: { documentId: string } = $props();

	let origin = $state<Origin | null>(null);
	let loading = $state(true);
	let problem = $state<string | null>(null);

	$effect(() => {
		const id = documentId;
		origin = null;
		void load(id);
	});

	async function load(id: string) {
		loading = true;
		problem = null;
		try {
			const found = await unwrap(
				api.GET('/api/v1/documents/{id}/origin', { params: { path: { id } } })
			);
			if (id === documentId) origin = found;
		} catch (error) {
			if (id === documentId) problem = describeError(error);
		} finally {
			if (id === documentId) loading = false;
		}
	}

	// What the mail was marked with on the server shows too.
	const people = (list: readonly Address[]) =>
		list.map((item) => (item.name ? `${item.name} <${item.address}>` : item.address)).join(', ');

	const mailRows = (mail: MailOrigin) =>
		[
			[m.origin_channel(), m.origin_channel_mail()],
			[m.origin_mailbox(), mail.mailbox],
			[m.origin_rule(), mail.rule ?? m.origin_fallback()],
			[m.origin_from(), people(mail.sender)],
			[m.origin_to(), people(mail.to)],
			[m.origin_cc(), people(mail.cc)],
			[m.origin_subject(), mail.subject],
			// Normal importance says nothing; high and low do.
			[
				m.origin_importance(),
				mail.importance && mail.importance !== 'normal' ? importanceLabel(mail.importance) : ''
			],
			[m.origin_keywords(), (mail.keywords ?? []).join(', ')],
			[m.origin_flag(), mail.flag ? flagLabel(mail.flag) : ''],
			[m.origin_received(), formatMoment(mail.arrived_at)],
			[m.origin_forwarded(), people(mail.forwarded_by)],
			[m.origin_file(), mail.role === 'attachment' ? (mail.filename ?? '') : '']
		] as [string, string][];

	const folderRows = (folder: FolderOrigin) =>
		[
			[m.origin_channel(), m.origin_channel_folder()],
			[m.origin_folder(), folder.folder],
			[m.origin_rule(), folder.rule ?? m.origin_folder_fallback()],
			[m.origin_subfolder(), folder.subfolder ? `${folder.subfolder}/` : ''],
			[m.origin_filename(), folder.filename],
			[m.origin_read(), formatMoment(folder.read_at)]
		] as [string, string][];

	const rows = $derived(
		(origin?.mail ? mailRows(origin.mail) : origin?.folder ? folderRows(origin.folder) : []).filter(
			([, value]) => value
		)
	);
	const shown = $derived(rows.length > 0);
</script>

{#if loading || problem || shown}
	<Card.Root as="section" size="sm" aria-labelledby="origin-title">
		<div class="px-1 pb-1">
			<SectionTitle size="card" id="origin-title">{m.origin_title()}</SectionTitle>
		</div>
		{#if loading}
			<div class="flex flex-col gap-2 px-1 pb-1" aria-hidden="true">
				<Skeleton class="h-4 w-2/3" />
				<Skeleton class="h-4 w-1/2" />
				<Skeleton class="h-4 w-3/4" />
			</div>
		{:else if shown}
			<DetailList {rows} class="px-1 pb-1" />
		{/if}
		{#if problem}<LoadProblem {problem} onretry={() => void load(documentId)} />{/if}
	</Card.Root>
{/if}
