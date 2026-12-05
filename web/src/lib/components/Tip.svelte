<script lang="ts" module>
	/** The trigger's props without what makes a control of it: a tab stop, `disabled` and the
	 * `type` of a button. Every other stays, the one under a symbol too (a spread copies it,
	 * `Object.entries` does not): it is the attachment by which the tooltip learns its element,
	 * and without it the box opens but stands nowhere. */
	export function quiet(props: Record<string, unknown>): Record<string, unknown> {
		const rest = { ...props };
		for (const control of ['tabindex', 'disabled', 'type']) delete rest[control];
		return rest;
	}
</script>

<script lang="ts">
	import { flushSync, type Snippet } from 'svelte';
	import TipProps from '#lib/components/TipProps.svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';

	// The app's tooltip on an element that is no control of its own: a name, a count, a bar, a
	// chip (web/DESIGN.md, "Help and tooltips"; Tobi, 04.12.2026: no tooltip of the browser, no
	// native `title`). Render the element in `children` and spread the props it gets on it: they
	// open the tooltip on hover. It stays out of the tab order, as a native title kept it; what
	// the tooltip says is also there for a screen reader or a phone in another way. `disabled`
	// keeps it closed (`CutText`: the text is not cut off). Without `text` the element alone.
	//
	// The tooltip itself (its provider, root, trigger and box) comes with the first pointer, not
	// with the element: a list shows hundreds of chips and names, and a tooltip for each took
	// longer to build than the list. The element is one and the same throughout: it waits for
	// the pointer, then takes the trigger's props (`TipProps`), and the trigger learns of the
	// pointer that brought it, so the tooltip opens on that very hover.
	let {
		text,
		disabled = false,
		children
	}: {
		text: string | null | undefined;
		disabled?: boolean;
		children: Snippet<[Record<string, unknown>]>;
	} = $props();

	let wanted = $state(false);
	let trigger = $state.raw<Record<string, unknown> | null>(null);

	function come(event: PointerEvent) {
		// A finger opens no tooltip, so it brings none.
		if (event.pointerType === 'touch') return;
		wanted = true;
		// Within this event: the trigger's props are on the element before the pointer moves
		// on or leaves.
		flushSync();
		const handler = trigger?.[`on${event.type}`];
		if (typeof handler === 'function') handler(event);
	}

	/** What the element gets until the pointer comes. */
	const waiting = { onpointerenter: come, onpointermove: come };
</script>

{@render children(text ? (trigger ?? waiting) : {})}
{#if text && wanted}
	<Tooltip.Root>
		<Tooltip.Trigger {disabled}>
			{#snippet child({ props })}
				<TipProps props={quiet(props)} to={(next) => (trigger = next)} />
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content>{text}</Tooltip.Content>
	</Tooltip.Root>
{/if}
