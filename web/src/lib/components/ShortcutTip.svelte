<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
	import type { Snippet } from 'svelte';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import { hinted, keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import type { Shortcut } from '#lib/shortcuts.ts';

	// A button with text whose shortcut stands in a tooltip, beside its name (web/DESIGN.md,
	// "Keyboard shortcuts"): the button stays as it is. Without a hint (a phone, the shortcuts of a
	// single key off) no tooltip, as with every button with text. The button takes the props.
	let {
		shortcut,
		label,
		children
	}: {
		shortcut: Shortcut;
		/** The button's name, as it stands on it. */
		label: string;
		children: Snippet<[Record<string, unknown>]>;
	} = $props();
</script>

{#if hinted(shortcut)}
	<Tooltip.Root>
		<Tooltip.Trigger>
			{#snippet child({ props })}
				{@render children({ ...props, 'aria-keyshortcuts': keyshortcuts(shortcut) })}
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content>
			{label}
			<ShortcutKeys {shortcut} plain class="ml-1.5" />
		</Tooltip.Content>
	</Tooltip.Root>
{:else}
	{@render children({})}
{/if}
