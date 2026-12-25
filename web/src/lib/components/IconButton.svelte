<script lang="ts" module>
	/** The room of an icon button by its size, for a placeholder that stands in its place in a
	 * row without one; the rows line up. */
	export const ICON_BUTTON_ROOM = { default: 'size-10 max-sm:size-11', sm: 'size-8' } as const;
</script>

<script lang="ts">
	import { mergeProps } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import type { HTMLAnchorAttributes, HTMLButtonAttributes } from 'svelte/elements';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import { Button, type ButtonVariant } from '#lib/components/ui/button/index.ts';
	import { keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import type { Shortcut } from '#lib/shortcuts.ts';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import { cn } from '#lib/utils.ts';

	// A button with an icon only (web/DESIGN.md, "Buttons"): `label` is its name and its tooltip.
	// A rectangle like every button: 40 px (`default`) on pages and in bars, 32 px (`sm`) in rows
	// and cards. On a phone it takes 44 px, a small one by a larger invisible hit area. Spread a
	// trigger's props on it (a menu's "…") to open something; they are merged with the tooltip's.
	// A `shortcut` stands in the tooltip beside the name, while it acts (`ShortcutKeys`).
	let {
		label,
		hint,
		variant = 'ghost',
		size = 'default',
		tooltip = true,
		side = 'top',
		shortcut,
		class: className,
		ref = $bindable(null),
		children,
		...rest
	}: HTMLButtonAttributes &
		HTMLAnchorAttributes & {
			label: string;
			/** A shorter tooltip than the name, where the name says more for a screen reader. */
			hint?: string;
			variant?: ButtonVariant;
			size?: 'default' | 'sm';
			/** Its action runs: held, with the focus it has (`Button`). */
			busy?: boolean;
			/** Off where the label already stands next to it. */
			tooltip?: boolean;
			side?: 'top' | 'bottom' | 'left' | 'right';
			/** The shortcut that presses it. */
			shortcut?: Shortcut;
			ref?: HTMLElement | null;
			children: Snippet;
		} = $props();

	// The small one's hit area comes with its size (`icon-sm` of `ui/button`).
	const look = $derived(cn(size === 'sm' ? '' : 'max-sm:size-11', className));
</script>

{#if tooltip}
	<Tooltip.Root>
		<Tooltip.Trigger>
			{#snippet child({ props })}
				<Button
					bind:ref
					{...mergeProps(props, rest)}
					aria-label={label}
					aria-keyshortcuts={keyshortcuts(shortcut)}
					{variant}
					size={size === 'sm' ? 'icon-sm' : 'icon'}
					class={look}
				>
					{@render children()}
				</Button>
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content {side}>
			{hint ?? label}
			<ShortcutKeys {shortcut} plain class="ml-1.5" />
		</Tooltip.Content>
	</Tooltip.Root>
{:else}
	<Button
		bind:ref
		{...rest}
		aria-label={label}
		{variant}
		size={size === 'sm' ? 'icon-sm' : 'icon'}
		class={look}
	>
		{@render children()}
	</Button>
{/if}
