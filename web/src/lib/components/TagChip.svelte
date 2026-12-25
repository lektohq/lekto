<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-fields.md`.
	import { chipStyle, isHex } from '#lib/colors.ts';
	import type { TagLook } from '#lib/tag-scopes.ts';
	import { cn } from '#lib/utils.ts';

	/** The colours of a chip, a pill like every chip (web/DESIGN.md, "Chips"): filled for a tag,
	 * filled with an edge for a topic, outlined for a group; in `color` where it has one
	 * (`chipStyle` sets the variables). An own colour may be close to the card (white in light,
	 * black in dark): with `ring`, a faint ring keeps a tag's shape. A closed tag
	 * (web/DESIGN.md, "Closed tags") is muted with a hairline, whatever its colour. */
	function chipLook(
		kind: TagLook | 'closed',
		given: string | null | undefined,
		ring = true
	): string {
		const color = kind === 'closed' ? null : given;
		const coloured = chipStyle(color) !== null;
		return cn(
			'inline-flex max-w-full min-w-0 items-center gap-1',
			'rounded-full',
			(kind === 'topic' || kind === 'closed') && 'border',
			!coloured &&
				(kind === 'closed'
					? 'bg-muted text-muted-foreground'
					: kind === 'topic'
						? 'border-primary/25 bg-primary/10'
						: kind === 'group'
							? 'border bg-background'
							: 'bg-secondary'),
			coloured &&
				(kind === 'group'
					? 'border border-(--chip-fg)/45 bg-background text-(--chip-fg)'
					: cn(
							'bg-(--chip-bg) font-medium text-(--chip-fg)',
							kind === 'topic' && 'border-(--chip-fg)/25'
						)),
			isHex(color) && 'chip-own',
			isHex(color) && kind === 'tag' && ring && 'ring-1 ring-(--chip-fg)/15 ring-inset'
		);
	}
</script>

<script lang="ts">
	import Ban from '@lucide/svelte/icons/ban';
	import { mergeProps } from 'bits-ui';
	import LucideIcon from '#lib/components/LucideIcon.svelte';
	import Tip from '#lib/components/Tip.svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import * as Popover from '#lib/components/ui/popover/index.ts';
	import type { Tag } from '#lib/masterdata.svelte.ts';
	import { disabledWhen } from '#lib/disabled-when.ts';
	import { pathLabel } from '#lib/tags.ts';
	import type { Snippet } from 'svelte';
	import ChipRemove from '#lib/components/ChipRemove.svelte';
	import { steadyText } from '#lib/steady-text.ts';
	import { TONE_FILL } from '#lib/tones.ts';
	import { m } from '#lib/paraglide/messages.js';

	// A tag as a chip: its icon and own name in its colour, the path as tooltip and, where
	// `interactive`, on a tap; a group outlined, a topic with an edge;
	// `onremove` adds a button that removes it; `onpick` makes the name a button that opens a
	// choice (the one topic of a `TagPicker`). On a phone both take a finger's tap
	// beyond their edges (44 pixels high; the button also to its right, never over the name).
	// With `pressed` it is a toggle, a filter's value (`FacetChips`): chosen, a ring of the
	// primary colour inside its edge keeps its own colour readable, and its name turns bolder at the
	// width it has unchosen (web/DESIGN.md, "Chips", "Steady layout"); `end` follows the name (a
	// count), `tooltip` names it beyond its name (a tag's path). With `change` it shows a change
	// of the tags (web/DESIGN.md, "Change preview"): an added tag green, a removed one red and
	// struck through, each in the lane's tone instead of its own colour. `excluded`: a value the
	// filters leave out, in its colour with ⊘ and a dashed edge in the warning colour, "nicht"
	// for a screen reader; a toggle `aria-pressed="mixed"` (web/DESIGN.md, "Filter bar").
	let {
		tag,
		look = 'tag',
		interactive = false,
		size = 'md',
		onremove,
		removeLabel = '',
		onpick,
		pickLabel = '',
		expanded = false,
		pressed,
		disabled = false,
		onclick,
		tooltip,
		end,
		name,
		change,
		excluded = false
	}: {
		tag: Pick<Tag, 'id' | 'name' | 'path'> & Partial<Pick<Tag, 'icon' | 'color' | 'closed'>>;
		look?: TagLook;
		interactive?: boolean;
		size?: 'sm' | 'md';
		onremove?: () => void;
		removeLabel?: string;
		onpick?: () => void;
		pickLabel?: string;
		/** Whether the choice `onpick` opens is open. */
		expanded?: boolean;
		/** A toggle: chosen or not. */
		pressed?: boolean;
		/** A toggle that holds nothing now: greyed, not to choose. */
		disabled?: boolean;
		onclick?: () => void;
		/** The app's tooltip of a toggle (else the path; web/DESIGN.md, "Help and tooltips"). */
		tooltip?: string;
		end?: Snippet;
		/** The name drawn by the caller, where it marks letters in it (the filters' search). */
		name?: Snippet;
		change?: 'added' | 'removed';
		excluded?: boolean;
	} = $props();

	const path = $derived(pathLabel(tag));
	const nested = $derived(tag.path.length > 1);
	// A closed tag (web/DESIGN.md, "Closed tags"): muted, without its colour, its icon kept.
	const closed = $derived(!change && pressed === undefined && tag.closed === true);
	const style = $derived(change || closed ? null : chipStyle(tag.color));
	const tip = $derived(closed ? m.tag_closed_title({ path }) : path);
	// After the look of its kind, so its edge wins.
	const left = 'border border-dashed border-destructive/70';
</script>

{#snippet mark()}
	{#if excluded}
		<Ban
			class={cn('shrink-0 text-destructive', size === 'sm' ? 'size-3' : 'size-3.5')}
			aria-hidden="true"
		/>
		<span class="sr-only">{m.filter_not()}</span>
	{/if}
{/snippet}

{#if pressed !== undefined}
	<Tooltip.Root>
		<Tooltip.Trigger>
			{#snippet child({ props })}
				<button
					{...mergeProps(props, { onclick })}
					type="button"
					aria-pressed={excluded ? 'mixed' : pressed}
					{@attach disabledWhen(disabled)}
					{style}
					class={cn(
						// The chosen chip's ring takes the place of the faint one.
						chipLook(look, tag.color, !pressed),
						size === 'sm' ? 'h-6 px-2 text-xs' : 'h-8 px-3 text-sm',
						'relative transition-shadow max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-1.5',
						// Chosen: 2 px of `primary` at the pill's edge and 2 px of the card inside it,
						// all within the pill (web/DESIGN.md, "Chips"); an edged chip's own edge is one
						// of the 2 px.
						pressed &&
							!excluded &&
							(look !== 'tag'
								? 'border-primary ring-3 inset-ring-1 ring-card inset-ring-primary ring-inset'
								: 'ring-4 inset-ring-2 ring-card inset-ring-primary ring-inset'),
						excluded && left,
						'disabled:cursor-default disabled:opacity-50 aria-disabled:cursor-default aria-disabled:opacity-50'
					)}
				>
					{@render mark()}
					{#if tag.icon}
						<LucideIcon name={tag.icon} class={size === 'sm' ? 'size-3' : 'size-3.5'} />
					{/if}
					<span
						class={cn(
							'steady-weight min-w-0 [--steady-weight:var(--font-weight-semibold)]',
							pressed && 'font-semibold'
						)}
						{@attach steadyText}
					>
						<span class="truncate">{tag.name}</span>
					</span>
					{@render end?.()}
				</button>
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content>{tooltip ?? path}</Tooltip.Content>
	</Tooltip.Root>
{:else}
	<Tip text={tip}>
		{#snippet children(props)}
			<span
				{...props}
				class={cn(
					change
						? cn(
								chipLook('tag', null),
								'font-medium',
								TONE_FILL[change === 'added' ? 'green' : 'red']
							)
						: chipLook(closed ? 'closed' : look, tag.color),
					size === 'sm' ? 'h-6 pl-2 text-xs' : 'h-8 pl-3 text-sm',
					onremove ? (size === 'sm' ? 'pr-0.75' : 'pr-1') : size === 'sm' ? 'pr-2' : 'pr-3',
					excluded && left
				)}
				{style}
				data-color={tag.color ?? undefined}
				data-closed={closed || undefined}
			>
				{@render mark()}
				{#if tag.icon}
					<LucideIcon name={tag.icon} class={size === 'sm' ? 'size-3' : 'size-3.5'} />
				{/if}
				{#if onpick}
					<button
						type="button"
						class={cn(
							'min-w-0 truncate rounded-full hover:underline',
							size === 'sm' ? 'max-sm:-my-3.5 max-sm:py-3.5' : 'max-sm:-my-3 max-sm:py-3'
						)}
						aria-label={pickLabel}
						aria-haspopup="dialog"
						aria-expanded={expanded}
						onclick={onpick}
					>
						{tag.name}
					</button>
				{:else if interactive && nested}
					<Popover.Root>
						<Popover.Trigger
							class={cn(
								'min-w-0 truncate hover:underline',
								'rounded-full',
								size === 'sm' ? 'max-sm:-my-3.5 max-sm:py-3.5' : 'max-sm:-my-3 max-sm:py-3'
							)}
							aria-label={path}
						>
							{tag.name}
						</Popover.Trigger>
						<Popover.Content
							aria-label={tag.name}
							class="w-auto max-w-72 px-3 py-2 text-sm"
							side="top"
						>
							{path}
						</Popover.Content>
					</Popover.Root>
				{:else}
					<span class={cn('min-w-0 truncate', change === 'removed' && 'line-through')}>
						{#if name}{@render name()}{:else}{tag.name}{/if}
					</span>
				{/if}
				{#if onremove}
					<ChipRemove
						{size}
						overName={!onpick && !(interactive && nested)}
						label={removeLabel}
						onclick={onremove}
					/>
				{/if}
			</span>
		{/snippet}
	</Tip>
{/if}
