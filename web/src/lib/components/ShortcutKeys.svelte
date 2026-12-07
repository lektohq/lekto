<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
	import KeyHint from '#lib/components/KeyHint.svelte';
	import { hinted } from '#lib/shortcut-hints.svelte.ts';
	import { keyCaps, type Shortcut } from '#lib/shortcuts.ts';
	import { cn } from '#lib/utils.ts';

	// The key of a shortcut in place (web/DESIGN.md, "Keyboard shortcuts"): as keys at the right of
	// a menu item, as plain text in a tooltip. Never broken over two lines; only where it acts
	// now (`hinted`). For the eye only: the element says it by `aria-keyshortcuts`.
	let {
		shortcut,
		plain = false,
		class: className
	}: { shortcut: Shortcut | undefined; plain?: boolean; class?: string } = $props();

	const caps = $derived(shortcut ? shortcut.keys[0].flatMap(keyCaps) : []);
</script>

{#if hinted(shortcut)}
	{#if plain}
		<span class={cn('font-mono whitespace-nowrap opacity-70', className)} aria-hidden="true">
			{caps.join(' ')}
		</span>
	{:else}
		<span
			class={cn('inline-flex shrink-0 items-center gap-1 whitespace-nowrap', className)}
			aria-hidden="true"
		>
			{#each caps as cap, index (index)}<KeyHint key={cap} />{/each}
		</span>
	{/if}
{/if}
