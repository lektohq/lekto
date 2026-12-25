<script lang="ts">
	import Ban from '@lucide/svelte/icons/ban';
	import ChipRemove from '#lib/components/ChipRemove.svelte';
	import { disabledWhen } from '#lib/disabled-when.ts';
	import { m } from '#lib/paraglide/messages.js';
	import type { Snippet } from 'svelte';
	import { steadyText } from '#lib/steady-text.ts';
	import { cn } from '#lib/utils.ts';

	// The one chip (web/DESIGN.md, "Chips"): a pill with an optional icon and a name. `neutral`
	// for free values and search words, `outline` for a group or a quiet value, `selected` for
	// what is chosen (an active filter), `add` the dashed "+ …" that opens a picker. With
	// `pressed` it is a toggle (`aria-pressed`): on, it takes the selected look and a bolder name
	// at the width it has off, and the chips beside it stay (web/DESIGN.md, "Steady layout");
	// with `onremove` it has a ✕. With `href` it is a link in the look of a toggle, `current` the
	// chosen one (`aria-current`): the lenses on a phone. `mark` draws a value the filters leave
	// out (`not`: ⊘ and a dashed edge in the warning colour, "nicht" for a screen reader; a
	// toggle `aria-pressed="mixed"`) or the documents that lack a kind (`none`: the same pill,
	// its name says "Ohne …").
	// Tags and topics in their colours are `TagChip`, drawn in the same shape.
	let {
		variant = 'neutral',
		size = 'md',
		pressed,
		href,
		current = false,
		disabled = false,
		busy = false,
		onclick,
		onremove,
		removeLabel = '',
		mark,
		icon,
		class: className,
		children,
		...rest
	}: {
		variant?: 'neutral' | 'outline' | 'selected' | 'add';
		size?: 'sm' | 'md';
		/** A toggle: on or off. */
		pressed?: boolean;
		/** A link chip; `current` marks the one shown. */
		href?: string;
		current?: boolean;
		/** A chip that does nothing now; it keeps the focus it has. */
		disabled?: boolean;
		/** Its action runs: the chip, or its ✕, waits in its place, with the focus it has. */
		busy?: boolean;
		onclick?: (event: MouseEvent) => void;
		onremove?: () => void;
		removeLabel?: string;
		/** Left out (`not`) or lacking (`none`), drawn so (web/DESIGN.md, "Filter bar"). */
		mark?: 'not' | 'none';
		icon?: Snippet;
		class?: string;
		children: Snippet;
		[key: string]: unknown;
	} = $props();

	const link = $derived(href !== undefined);
	const toggle = $derived(pressed !== undefined || link);
	const on = $derived(link ? current : pressed);
	const look = $derived(
		cn(
			'inline-flex max-w-full min-w-0 items-center gap-1.5 rounded-full whitespace-nowrap transition-colors',
			size === 'sm' ? 'h-6 px-2 text-xs' : 'h-8 px-3 text-sm',
			onremove && (size === 'sm' ? 'pr-0.75' : 'pr-1'),
			mark
				? 'border border-dashed border-destructive/60 bg-card text-foreground'
				: toggle
					? on
						? 'border border-primary/45 bg-panel text-brand'
						: 'border bg-card hover:bg-secondary disabled:hover:bg-card aria-disabled:hover:bg-card'
					: {
							neutral: 'bg-secondary text-foreground',
							outline: 'border bg-card',
							selected: 'border border-primary/45 bg-panel text-brand',
							add: 'border border-dashed border-muted-foreground/50 text-brand hover:bg-secondary disabled:hover:bg-transparent'
						}[variant],
			'disabled:cursor-default disabled:opacity-50 aria-disabled:cursor-default aria-disabled:opacity-50',
			// A finger's tap on a phone: 44 pixels high around the pill.
			(toggle || variant === 'add' || onclick) &&
				'relative max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-1.5',
			className
		)
	);
</script>

{#snippet marked()}
	{#if mark}
		<Ban class="size-3.5 shrink-0 text-destructive" aria-hidden="true" />
	{/if}
	{@render icon?.()}
	{#if mark === 'not'}<span class="sr-only">{m.filter_not()}</span>{/if}
{/snippet}

{#snippet steady()}
	<span class={cn('steady-weight min-w-0', on && 'font-medium')} {@attach steadyText}>
		<span class="truncate">{@render children()}</span>
	</span>
{/snippet}

{#if link}
	<a {href} aria-current={current ? 'page' : undefined} {onclick} class={look} {...rest}>
		{@render marked()}
		{@render steady()}
	</a>
{:else if toggle || variant === 'add' || onclick}
	<button
		type="button"
		aria-pressed={mark === 'not' ? 'mixed' : pressed}
		{onclick}
		class={look}
		{...rest}
		{@attach disabledWhen(disabled, busy)}
	>
		{@render marked()}
		{#if toggle}
			{@render steady()}
		{:else}
			<span class="min-w-0 truncate">{@render children()}</span>
		{/if}
	</button>
{:else}
	<span class={look} {...rest}>
		{@render marked()}
		<span class="min-w-0 truncate">{@render children()}</span>
		{#if onremove}
			<ChipRemove {size} {busy} label={removeLabel} onclick={onremove} />
		{/if}
	</span>
{/if}
