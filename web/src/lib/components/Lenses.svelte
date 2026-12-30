<script lang="ts">
	import Bookmark from '@lucide/svelte/icons/bookmark';
	import Files from '@lucide/svelte/icons/files';
	import ListOrdered from '@lucide/svelte/icons/list-ordered';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import type { PresetWay } from '#lib/components/presets/PresetImportDialog.svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import type { Lens } from '#lib/lenses.ts';
	import { m } from '#lib/paraglide/messages.js';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import AlertDot from '#lib/components/AlertDot.svelte';
	import Chip from '#lib/components/Chip.svelte';
	import { formatNumber } from '#lib/i18n.ts';
	import { DOWNWARD_FADE, downwards, reveal } from '#lib/sideways.ts';

	// The user's lenses as links: all documents first, then the trash (`trashHref`, how many lie
	// there as `counts.trash`, none at nought), then each lens after a line, each with how many
	// documents it shows (`counts`); `onadd` offers a new one from the filters (with `onimport` in
	// a menu beside an import from `lektohq/lekto-presets` or pasted), `onorder` from two
	// lenses on puts them in order (`LensOrder`). The first two
	// stand where they stand, however many lenses follow: in the list, more than five lenses scroll
	// in a column of their own, with a fade at the cut edge and the open one in view.
	// Above the filters beside the list a navigation without a card (`list`; web/DESIGN.md,
	// "Lenses"), on a phone a row of chips (`chips`).
	let {
		lenses,
		active,
		href,
		allHref,
		changed = false,
		onadd,
		onimport,
		onorder,
		counts = {},
		trashHref,
		variant = 'list'
	}: {
		lenses: readonly Lens[];
		/** The open lens; null: all documents. */
		active: string | null;
		href: (lens: Lens) => string;
		allHref: string;
		/** The open lens differs from what the page shows. */
		changed?: boolean;
		onadd?: () => void;
		/** Import lenses of a preset, chosen or pasted. */
		onimport?: (way: PresetWay) => void;
		onorder?: () => void;
		/** How many documents each shows, by lens id (`all` for all documents, `trash` for the
		 * trash); none: unknown. */
		counts?: Readonly<Record<string, number>>;
		/** The way to the trash; none: no entry. */
		trashHref?: string;
		variant?: 'list' | 'chips';
	} = $props();

	const id = $props.id();
	const entries = $derived(
		lenses.map((lens) => ({ id: lens.id, name: lens.name, href: href(lens) }))
	);
	const trashed = $derived(counts.trash ?? 0);
	// Order is something to set from two lenses on.
	const orderable = $derived(onorder !== undefined && lenses.length > 1);

	let column = $state<HTMLElement | null>(null);
	$effect(() => {
		void active;
		void entries;
		reveal(column, '[aria-current="page"]');
	});
</script>

{#snippet item(
	link: string,
	name: string,
	icon: typeof Files,
	count: number | undefined,
	current: boolean,
	lens: boolean
)}
	{const Icon = $derived(icon)}
	<li>
		<a
			href={link}
			aria-current={current ? 'page' : undefined}
			class={[
				'flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm hover:bg-secondary focus-visible:-outline-offset-2',
				current && 'bg-secondary font-medium'
			]}
		>
			<Icon
				class={['size-4 shrink-0', current ? 'text-brand' : 'text-muted-foreground']}
				aria-hidden="true"
			/>
			<span class="min-w-0 flex-1 truncate">{name}</span>
			{#if count !== undefined}
				<span class="text-xs text-muted-foreground tabular-nums">{formatNumber(count)}</span>
			{/if}
			{#if current && changed && lens}
				<AlertDot tone="yellow" label={m.lens_changed_mark()} />
			{/if}
		</a>
	</li>
{/snippet}

{#snippet addMenu(add: () => void, take: (way: PresetWay) => void)}
	<DropdownMenu.Content align="end" class="w-64">
		<DropdownMenu.Item onSelect={add}>{m.lens_new()}</DropdownMenu.Item>
		<DropdownMenu.Item onSelect={() => take('catalog')}>{m.preset_new_catalog()}</DropdownMenu.Item>
		<DropdownMenu.Item onSelect={() => take('paste')}>{m.preset_new_paste()}</DropdownMenu.Item>
	</DropdownMenu.Content>
{/snippet}

{#if variant === 'list'}
	<nav class="flex flex-col gap-0.5" aria-labelledby="{id}-title">
		<div class="flex h-9 items-center gap-2 pl-2.5">
			<Eyebrow as="h2" id="{id}-title" class="m-0 flex-1 tracking-wider">
				{m.lens_title()}
			</Eyebrow>
			{#if orderable}
				<IconButton label={m.lens_order()} variant="ghost" size="sm" onclick={onorder}>
					<ListOrdered aria-hidden="true" />
				</IconButton>
			{/if}
			{#if onadd && onimport}
				<DropdownMenu.Root>
					<DropdownMenu.Trigger>
						{#snippet child({ props })}
							<IconButton
								{...props}
								label={m.lens_new()}
								variant="ghost"
								size="sm"
								class="text-brand"
							>
								<Plus aria-hidden="true" />
							</IconButton>
						{/snippet}
					</DropdownMenu.Trigger>
					{@render addMenu(onadd, onimport)}
				</DropdownMenu.Root>
			{:else if onadd}
				<IconButton
					label={m.lens_new()}
					variant="ghost"
					size="sm"
					class="text-brand"
					onclick={onadd}
				>
					<Plus aria-hidden="true" />
				</IconButton>
			{/if}
		</div>
		<ul class="flex flex-col gap-0.5">
			{@render item(allHref, m.lens_all(), Files, counts.all, active === null, false)}
			{#if trashHref}
				{@render item(
					trashHref,
					m.trash_title(),
					Trash2,
					trashed > 0 ? trashed : undefined,
					false,
					false
				)}
			{/if}
		</ul>
		{#if entries.length > 0}
			<hr class="mx-2.5 my-1.5 border-border" />
			<!-- Five lenses: 5 × 36 px and 4 gaps of 2 px. -->
			<ul
				bind:this={column}
				{@attach downwards}
				class={[
					'flex max-h-[11.75rem] [scrollbar-width:none] flex-col gap-0.5 overflow-y-auto',
					DOWNWARD_FADE
				]}
			>
				{#each entries as entry (entry.id)}
					{@render item(
						entry.href,
						entry.name,
						Bookmark,
						counts[entry.id],
						entry.id === active,
						true
					)}
				{/each}
			</ul>
		{/if}
	</nav>
{:else}
	<nav class="-mx-4 -my-1.5 flex gap-1.5 overflow-x-auto px-4 py-1.5" aria-label={m.lens_title()}>
		<Chip href={allHref} current={active === null} class="shrink-0">{m.lens_all()}</Chip>
		{#if trashHref}
			<Chip href={trashHref} class="shrink-0">
				{#snippet icon()}<Trash2 class="size-4 shrink-0" aria-hidden="true" />{/snippet}
				{m.trash_title()}
				{#if trashed > 0}
					<span class="text-xs text-muted-foreground tabular-nums">{formatNumber(trashed)}</span>
				{/if}
			</Chip>
		{/if}
		{#if entries.length > 0 || onadd}
			<span class="mx-1 h-5 w-px shrink-0 self-center bg-border" aria-hidden="true"></span>
		{/if}
		{#each entries as entry (entry.id)}
			<Chip href={entry.href} current={entry.id === active} class="shrink-0">{entry.name}</Chip>
		{/each}
		{#if onadd && onimport}
			<DropdownMenu.Root>
				<DropdownMenu.Trigger>
					{#snippet child({ props })}
						<Chip {...props} variant="add" class="shrink-0">
							{#snippet icon()}<Plus class="size-4 shrink-0" aria-hidden="true" />{/snippet}
							{m.lens_new()}
						</Chip>
					{/snippet}
				</DropdownMenu.Trigger>
				{@render addMenu(onadd, onimport)}
			</DropdownMenu.Root>
		{:else if onadd}
			<Chip variant="add" class="shrink-0" onclick={onadd}>
				{#snippet icon()}<Plus class="size-4 shrink-0" aria-hidden="true" />{/snippet}
				{m.lens_new()}
			</Chip>
		{/if}
		{#if orderable}
			<Chip variant="add" class="shrink-0" onclick={onorder}>
				{#snippet icon()}<ListOrdered class="size-4 shrink-0" aria-hidden="true" />{/snippet}
				{m.lens_order_chip()}
			</Chip>
		{/if}
	</nav>
{/if}
