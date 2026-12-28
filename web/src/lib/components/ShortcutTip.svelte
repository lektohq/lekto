<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-keyboard.md`.
	import type { Snippet } from 'svelte';
	import Tip from '#lib/components/Tip.svelte';
	import { hinted, keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import type { Shortcut } from '#lib/shortcuts.ts';

	// A button with text whose shortcut stands in a tooltip, beside its name (web/DESIGN.md,
	// "Keyboard shortcuts"): the button stays as it is. Without a hint (a phone, the shortcuts of a
	// single key off) no tooltip, as with every button with text. The button takes the props.
	let {
		shortcut,
		label,
		children: button
	}: {
		shortcut: Shortcut;
		/** The button's name, as it stands on it. */
		label: string;
		children: Snippet<[Record<string, unknown>]>;
	} = $props();
</script>

<Tip text={hinted(shortcut) ? label : null} {shortcut}>
	{#snippet children(props)}
		{@render button({ ...props, 'aria-keyshortcuts': keyshortcuts(shortcut) })}
	{/snippet}
</Tip>
