<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import { documentHref } from '#lib/addresses.ts';
	import DocumentStateMarks from '#lib/components/DocumentStateMarks.svelte';
	import type { Snippet } from 'svelte';
	import type { components } from '#lib/api/schema.ts';
	import type { CardLine } from '#lib/card-fields.ts';
	import CardFields from '#lib/components/CardFields.svelte';
	import DocumentLink from '#lib/components/DocumentLink.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import CutText from '#lib/components/CutText.svelte';
	import DocumentThumb from '#lib/components/DocumentThumb.svelte';
	import InboxMark from '#lib/components/InboxMark.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import Tip from '#lib/components/Tip.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { dayOf } from '#lib/dates.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { documentParts, type Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { documentChips } from '#lib/tags.ts';
	import { cn } from '#lib/utils.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';

	// One document as a card of the grid, "sender on top" (web/DESIGN.md, "Document card"): its
	// contact (logo or initials) in a head of one line, and the first pages of a row stand
	// level, with "in the inbox" at its end while it stands open there; the first page, cut to
	// 4:3 from the top, with only the page count on it (as glass); then the title, bold, type
	// (with its icon) and date, and the shown topic, tags and groups of contact and type in one
	// line, "+n" for the rest. For admins the space of a document in a space they are no member
	// of; `children` adds a line; `fields`, the fields of a lens, stand below a line. With
	// `onchoose` (the selection mode of the list) the card is no link but the label of its box,
	// which starts its head: a tap chooses it; a chosen card has `bg-panel` and a primary edge.
	// With `onview` a click or a tap shows it in the Beam, a double click or a long press opens
	// the document (`DocumentLink`).
	let {
		document,
		lookup,
		href = documentHref(document.id),
		children,
		fields = [],
		chosen = false,
		onchoose,
		onview
	}: {
		document: components['schemas']['ListedDocument'];
		lookup: Lookup | null;
		href?: string;
		children?: Snippet;
		fields?: readonly CardLine[];
		chosen?: boolean;
		onchoose?: (chosen: boolean) => void;
		onview?: () => void;
	} = $props();

	const { contact, kind, foreign } = $derived(documentParts(document, lookup, session.user?.id));
	// The topic first, then the tags, then the groups of contact and type; three fit a line.
	const chips = $derived(
		lookup
			? documentChips(lookup.tags, document, [
					...(contact?.group_ids ?? []),
					...(kind?.group_ids ?? [])
				])
			: []
	);
	const FITS = 3;
	const rest = $derived(chips.slice(FITS));
	const uid = $props.id();
	/** What the card shows besides its name, for a screen reader: its states first. */
	const more = $derived(
		[
			'states',
			foreign && 'space',
			chips.length > 0 && 'tags',
			children && 'line',
			fields.length > 0 && 'fields',
			document.page_count && 'pages'
		]
			.filter(Boolean)
			.map((part) => `${uid}-${part}`)
			.join(' ')
	);
</script>

<!-- The inbox mark is a link of its own: it stands over the card's link, not inside it. -->
<div class="relative h-full min-w-0">
	<Card.Root
		size="flush"
		class={cn(
			'relative flex h-full min-w-0 flex-col overflow-hidden transition-colors has-[>a:hover]:border-primary has-[>label:hover]:border-primary',
			chosen && 'border-primary bg-panel'
		)}
	>
		<!-- Named by its title, then contact, type and date, not by what stands first; described by
		the rest. -->
		<DocumentLink
			{href}
			labelledby="{uid}-title {uid}-contact {uid}-type {uid}-date"
			describedby={more}
			choosing={onchoose !== undefined}
			{onview}
			class="group flex min-w-0 flex-1 flex-col text-sm"
		>
			<div
				class={cn(
					'flex h-10 shrink-0 items-center gap-2 border-b px-3 text-muted-foreground',
					document.in_inbox && 'pr-11'
				)}
			>
				{#if onchoose}
					<ChoiceBox
						checked={chosen}
						aria-label={m.bulk_select_document({ title: document.title })}
						onchange={(event) => onchoose(event.currentTarget.checked)}
					/>
				{/if}
				{#if contact}
					<ContactAvatar {contact} size="xs" />
					<CutText text={contact.name} id="{uid}-contact" class="min-w-0 truncate" />
				{:else}
					<span id="{uid}-contact" class="min-w-0 truncate">{m.doc_no_contact()}</span>
				{/if}
			</div>
			<div class="relative border-b">
				<!-- A hidden one dims its preview; its text stays full, its mark says it. -->
				<DocumentThumb
					id={document.id}
					pages={document.page_count}
					class={cn('aspect-[4/3] w-full', document.hidden && 'opacity-60')}
				/>
				{#if document.page_count}
					<span
						id="{uid}-pages"
						class="mark-glass absolute right-2 bottom-2 rounded-full bg-card/80 px-1.5 text-micro leading-[1.125rem] font-medium tabular-nums"
					>
						{m.doc_pages_short({ count: formatNumber(document.page_count) })}
					</span>
				{/if}
			</div>
			<div class="flex min-w-0 flex-1 flex-col gap-1 p-3">
				<span
					id="{uid}-title"
					class={cn(
						'line-clamp-2 leading-snug font-semibold break-words hyphens-auto',
						!onchoose && 'group-hover:underline'
					)}
				>
					{document.title}
				</span>
				<span
					class="flex min-w-0 flex-col gap-0.5 text-muted-foreground sm:flex-row sm:items-center sm:justify-between sm:gap-2"
				>
					<span class="flex min-w-0 items-center gap-1.5">
						<TypeIcon icon={kind?.icon} class="size-3.5 shrink-0" />
						<span id="{uid}-type" class="truncate">{kind?.name}</span>
					</span>
					<span id="{uid}-date" class="shrink-0 tabular-nums">
						{formatDate(dayOf(document))}
					</span>
				</span>
				{#if chips.length > 0}
					<span id="{uid}-tags" class="mt-1 flex min-w-0 items-center gap-1 overflow-hidden">
						{#each chips.slice(0, FITS) as chip (chip.tag.id)}
							<TagChip tag={chip.tag} look={chip.look} size="sm" />
						{/each}
						{#if rest.length > 0}
							<!-- The names of the rest, cut off here, on hover. -->
							<Tip text={rest.map((chip) => chip.tag.name).join(', ')}>
								{#snippet children(props)}
									<Badge {...props} variant="muted" class="shrink-0">+{rest.length}</Badge>
								{/snippet}
							</Tip>
						{/if}
					</span>
				{/if}
				{#if foreign}
					<Badge id="{uid}-space" variant="outline" class="w-fit">{foreign}</Badge>
				{/if}
				<span id="{uid}-states" class="contents">
					<DocumentStateMarks {document} class="mt-1" />
				</span>
				<div id="{uid}-line" class="contents">{@render children?.()}</div>
			</div>
			{#if fields.length > 0}
				<div id="{uid}-fields" class="mx-3 border-t py-2.5"><CardFields lines={fields} /></div>
			{/if}
		</DocumentLink>
	</Card.Root>
	{#if document.in_inbox}
		<InboxMark id={document.id} badge class="absolute top-2 right-2 z-10" />
	{/if}
</div>
