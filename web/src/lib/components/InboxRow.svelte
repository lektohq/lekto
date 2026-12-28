<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import CheckCheck from '@lucide/svelte/icons/check-check';
	import Eye from '@lucide/svelte/icons/eye';
	import Undo2 from '@lucide/svelte/icons/undo-2';
	import { documentHref } from '#lib/addresses.ts';
	import CutText from '#lib/components/CutText.svelte';
	import DocumentRow from '#lib/components/DocumentRow.svelte';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import LaneBadge from '#lib/components/LaneBadge.svelte';
	import ProcessingProgress from '#lib/components/ProcessingProgress.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { formatNumber, formatMoment } from '#lib/i18n.ts';
	import type { InboxItem } from '#lib/inbox-view.ts';
	import { byId, userLabel, type Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { waitsFor } from '#lib/inbox-groups.ts';
	import { session } from '#lib/session.svelte.ts';
	import { onlySpace, suggestedSpace, suggestionText } from '#lib/space-suggestion.ts';
	import { viaToken } from '#lib/via-token.ts';

	// One document of the inbox, by where it stands: in processing with its progress; yellow or
	// red with what it waits for in its group (a suggested space as the suggestion) and its
	// lane, on a desktop at the end of the row, on a phone under the tags (web/DESIGN.md,
	// "Inbox"); new calmly, marked and with "seen" (no call to act); done with how, when and by
	// whom, and "new again" for one seen. The actions stand beside the row's link; on a phone as
	// icons a finger can hit. `onview`: a click or a tap shows it in the Beam, a double click or
	// a long press opens it. With `onchoose` (the selection mode) the row is the label of its box.
	let {
		item,
		lookup,
		grouped = false,
		busy = false,
		chosen = false,
		onchoose,
		onseen,
		onunseen,
		onview
	}: {
		item: InboxItem;
		lookup: Lookup | null;
		/** The row stands under its group's title, which gives the lane: a phone shows no badge. */
		grouped?: boolean;
		/** An action of this row is running. */
		busy?: boolean;
		chosen?: boolean;
		onchoose?: (chosen: boolean) => void;
		onseen: (id: string) => void;
		onunseen: (id: string) => void;
		onview?: (id: string) => void;
	} = $props();

	const document = $derived(item.document);
	const done = $derived(item.done);
	const who = $derived.by(() => {
		if (!done) return '';
		if (done.by === session.user?.id) return viaToken(m.inbox_by_you(), done.via_token);
		const user = lookup ? byId(lookup.users).get(done.by) : undefined;
		return viaToken(user ? userLabel(user) : m.inbox_by_unknown(), done.via_token);
	});
	const when = $derived(done ? formatMoment(done.at) : '');
	// Waiting only for the space Lekto suggests: say which, and who would see it there.
	const suggestion = $derived(onlySpace(item.open) ? suggestedSpace(item.open) : null);
	const waiting = $derived(
		suggestion
			? suggestionText(suggestion, document.space_id, lookup, { id: session.user?.id })
			: (waitsFor(item, lookup) ??
					(item.open.length === 1
						? m.inbox_open_fields_one()
						: m.inbox_open_fields({ count: formatNumber(item.open.length) })))
	);
	const deciding = $derived(item.tab === 'review' || item.tab === 'intervene');
</script>

<DocumentRow
	{document}
	{lookup}
	href={documentHref(document.id, 'inbox')}
	onview={onview ? () => onview(document.id) : undefined}
	{chosen}
	{onchoose}
>
	{#if item.tab === 'processing'}
		<ProcessingProgress processing={document.processing} compact class="mt-1 max-w-48" />
	{:else if deciding}
		<!-- On a phone under the tags, two lines at most; the badge only without a title above. -->
		<span class="flex min-w-0 flex-col items-start gap-1 text-sm sm:hidden">
			{#if !grouped}<LaneBadge lane={document.lane} class="shrink-0" />{/if}
			<span class="line-clamp-2 max-w-full break-words text-muted-foreground">{waiting}</span>
		</span>
	{:else if item.tab === 'new'}
		<span class="flex items-center gap-1.5 text-sm font-medium text-brand">
			<span class="size-2 rounded-full bg-primary" aria-hidden="true"></span>
			{m.inbox_new()}
		</span>
	{:else if done}
		<span class="flex min-w-0 items-center gap-1.5 text-sm text-muted-foreground">
			{#if done.how === 'confirmed'}
				<CheckCheck class="size-4 shrink-0" aria-hidden="true" />
				<span class="truncate">{m.inbox_done_confirmed({ who, when })}</span>
			{:else}
				<Eye class="size-4 shrink-0" aria-hidden="true" />
				<span class="truncate">{m.inbox_done_seen({ who, when })}</span>
			{/if}
		</span>
	{/if}
	{#snippet aside()}
		{#if deciding}
			<!-- On a desktop at the end of the row: what it waits for, the lane at the outer right. -->
			<span class="hidden max-w-sm min-w-0 shrink items-center gap-3 sm:flex">
				<CutText
					text={waiting}
					class="line-clamp-2 min-w-0 text-sm break-words text-muted-foreground"
				/>
				<LaneBadge lane={document.lane} class="shrink-0" />
			</span>
		{:else if item.tab === 'new'}
			<ShortcutTip shortcut={SHORTCUTS.inboxSeen} label={m.inbox_seen()}>
				{#snippet children(props)}
					<Button
						{...props}
						variant="outline"
						size="sm-phone-icon"
						class="shrink-0"
						{busy}
						onclick={() => onseen(document.id)}
					>
						<Check aria-hidden="true" />
						<span class="max-sm:sr-only">{m.inbox_seen()}</span>
					</Button>
				{/snippet}
			</ShortcutTip>
		{:else if done?.how === 'seen'}
			<Button
				variant="ghost"
				size="sm-phone-icon"
				class="shrink-0"
				{busy}
				onclick={() => onunseen(document.id)}
			>
				<Undo2 aria-hidden="true" />
				<span class="max-sm:sr-only">{m.inbox_unseen()}</span>
			</Button>
		{/if}
	{/snippet}
</DocumentRow>
