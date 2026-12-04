<script lang="ts" module>
	/** The ✕ of a removable chip: round inside the pill, its tap reaching beyond its edges on the
	 * right and above and below, never over a name that is a target itself (a tag's name that
	 * opens its path or a choice). */
	export const CHIP_REMOVE =
		'relative grid size-6 shrink-0 place-items-center rounded-full opacity-70 hover:bg-background hover:opacity-100 after:absolute after:-inset-y-2.5 after:-right-2.5 after:left-0';
	/** On a phone it also reaches over the end of a name that is only text: 44 px wide, a
	 * finger's (web/DESIGN.md, "Touch targets"). */
	export const CHIP_REMOVE_BESIDE_TEXT = `${CHIP_REMOVE} max-sm:after:-left-2.5`;
	/** In a small chip (24 px) the circle is 16 px, 3 px clear of the pill's edge all round, so
	 * that it never lies on the edge; its tap reaches as far as the larger one's, 44 px on a
	 * phone (web/DESIGN.md, "Chips"). */
	const CHIP_REMOVE_SMALL =
		'relative grid size-4 shrink-0 place-items-center rounded-full opacity-70 hover:bg-background hover:opacity-100 after:absolute after:-inset-y-3.5 after:-right-3.5 after:left-0 max-sm:after:-left-3.5';
</script>

<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import type { Snippet } from 'svelte';
	import { steadyText } from '#lib/steady-text.ts';
	import { cn } from '#lib/utils.ts';

	// The one chip (web/DESIGN.md, "Chips"): a pill with an optional icon and a name. `neutral`
	// for free values and search words, `outline` for a group or a quiet value, `selected` for
	// what is chosen (an active filter), `add` the dashed "+ …" that opens a picker. With
	// `pressed` it is a toggle (`aria-pressed`): on, it takes the selected look and a bolder name
	// at the width it has off, so that the chips beside it stay (web/DESIGN.md, "Steady layout");
	// with `onremove` it has a ✕. With `href` it is a link in the look of a toggle, `current` the
	// chosen one (`aria-current`): the lenses on a phone.
	// Tags and topics in their colours are `TagChip`, drawn in the same shape.
	let {
		variant = 'neutral',
		size = 'md',
		pressed,
		href,
		current = false,
		onclick,
		onremove,
		removeLabel = '',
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
		onclick?: (event: MouseEvent) => void;
		onremove?: () => void;
		removeLabel?: string;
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
			toggle
				? on
					? 'border border-primary/45 bg-panel text-brand'
					: 'border bg-card hover:bg-secondary disabled:cursor-default disabled:opacity-50 disabled:hover:bg-card'
				: {
						neutral: 'bg-secondary text-foreground',
						outline: 'border bg-card',
						selected: 'border border-primary/45 bg-panel text-brand',
						add: 'border border-dashed border-muted-foreground/50 text-brand hover:bg-secondary'
					}[variant],
			// A finger's tap on a phone: 44 pixels high around the pill.
			(toggle || variant === 'add' || onclick) &&
				'relative max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-1.5',
			className
		)
	);
</script>

{#snippet steady()}
	<span class={cn('steady-weight min-w-0', on && 'font-medium')} {@attach steadyText}>
		<span class="truncate">{@render children()}</span>
	</span>
{/snippet}

{#if link}
	<a {href} aria-current={current ? 'page' : undefined} {onclick} class={look} {...rest}>
		{@render icon?.()}
		{@render steady()}
	</a>
{:else if toggle || variant === 'add' || onclick}
	<button type="button" aria-pressed={pressed} {onclick} class={look} {...rest}>
		{@render icon?.()}
		{#if toggle}
			{@render steady()}
		{:else}
			<span class="min-w-0 truncate">{@render children()}</span>
		{/if}
	</button>
{:else}
	<span class={look} {...rest}>
		{@render icon?.()}
		<span class="min-w-0 truncate">{@render children()}</span>
		{#if onremove}
			<button
				type="button"
				class={size === 'sm' ? CHIP_REMOVE_SMALL : CHIP_REMOVE_BESIDE_TEXT}
				aria-label={removeLabel}
				onclick={onremove}
			>
				<X class={size === 'sm' ? 'size-3' : 'size-3.5'} aria-hidden="true" />
			</button>
		{/if}
	</span>
{/if}
