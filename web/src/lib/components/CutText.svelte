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

	/** Whether a line of `node` is cut at its end. The widths the DOM tells in whole pixels miss
	 * a cut of less than one, which draws the ellipsis all the same: so the width of the text
	 * itself against the room it has, both in fractions of a pixel. */
	function cutAtEnd(node: HTMLElement, style: CSSStyleDeclaration): boolean {
		if (node.scrollWidth > node.clientWidth) return true;
		const text = document.createRange();
		text.selectNodeContents(node);
		const frame =
			parseFloat(style.paddingLeft) +
			parseFloat(style.paddingRight) +
			parseFloat(style.borderLeftWidth) +
			parseFloat(style.borderRightWidth);
		return text.getBoundingClientRect().width > node.getBoundingClientRect().width - frame;
	}

	function measure(event: PointerEvent) {
		const node = event.currentTarget as HTMLElement;
		const style = getComputedStyle(node);
		// One line (`truncate`) is cut at its end; lines that wrap (`line-clamp-2`) at their
		// last. The height only counts for the latter: a descender may stand a pixel below one.
		const wraps = style.whiteSpace !== 'nowrap';
		cut = cutAtEnd(node, style) || (wraps && node.scrollHeight > node.clientHeight);
	}
</script>

<Tip {text} disabled={!cut}>
	{#snippet children(props)}
		<span {...mergeProps({ onpointerenter: measure }, props)} {id} class={className}>{text}</span>
	{/snippet}
</Tip>
