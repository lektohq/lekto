<script lang="ts">
	import { mergeProps } from 'bits-ui';
	import Tip from '#lib/components/Tip.svelte';

	// A text that may be cut off (`truncate`, `line-clamp-2` in `class`): in full as the app's
	// tooltip, and only where it is cut off (web/DESIGN.md, "Help and tooltips"; Tobi, 04.12.2026).
	// Whether it is, the pointer measures as it comes: the width a card or a column leaves changes
	// with the window.
	let {
		text,
		id,
		class: className
	}: {
		text: string;
		id?: string;
		class?: string;
	} = $props();

	let cut = $state(false);

	function measure(event: PointerEvent) {
		const node = event.currentTarget as HTMLElement;
		// One line (`truncate`) is cut at its end; lines that wrap (`line-clamp-2`) at their
		// last. The height only counts for the latter: a descender may stand a pixel below one.
		const wraps = getComputedStyle(node).whiteSpace !== 'nowrap';
		cut = node.scrollWidth > node.clientWidth || (wraps && node.scrollHeight > node.clientHeight);
	}
</script>

<Tip {text} disabled={!cut}>
	{#snippet children(props)}
		<span {...mergeProps({ onpointerenter: measure }, props)} {id} class={className}>{text}</span>
	{/snippet}
</Tip>
