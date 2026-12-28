<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-fields.md`.
	/** The trigger's props without what makes a control of it: a tab stop, `disabled` and the
	 * `type` of a button. Every other stays, the one under a symbol too: the attachment by
	 * which the tooltip learns its element. */
	export function quiet(props: Record<string, unknown>): Record<string, unknown> {
		const rest = { ...props };
		for (const control of ['tabindex', 'disabled', 'type']) delete rest[control];
		return rest;
	}
</script>

<script lang="ts">
	import { flushSync, type ComponentProps, type Snippet } from 'svelte';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import TipProps from '#lib/components/TipProps.svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import type { Shortcut } from '#lib/shortcuts.ts';
	import { mayOpenTip } from '#lib/tips.svelte.ts';

	// The app's tooltip on an element: a name, a count, a bar, a chip, a button (web/DESIGN.md,
	// "Help and tooltips": no tooltip of the browser, no native `title`). Render the element in
	// `children` and spread the props it gets on it: they open the tooltip on hover, and on a
	// focus Tab brings where the element is a control. One that is none stays out of the tab
	// order; what the tooltip says is also there for a screen reader or a phone in another way.
	// `disabled` keeps it closed (`CutText`: the text is not cut off). A `shortcut` stands in it
	// beside the text, while it acts. Without `text` the element alone.
	//
	// The tooltip itself (its provider, root, trigger and box) comes with the first pointer or
	// focus, not with the element. The element is one and the same throughout: it waits for
	// them, then takes the trigger's props (`TipProps`), and the trigger learns of the event that
	// brought it, so the tooltip opens on that very hover.
	let {
		text,
		disabled = false,
		side = 'top',
		shortcut,
		class: className = '',
		children
	}: {
		text: string | null | undefined;
		disabled?: boolean;
		side?: ComponentProps<typeof Tooltip.Content>['side'];
		shortcut?: Shortcut;
		/** Of its box. */
		class?: string;
		children: Snippet<[Record<string, unknown>]>;
	} = $props();

	let wanted = $state(false);
	let trigger = $state.raw<Record<string, unknown> | null>(null);

	function bring(event: PointerEvent | FocusEvent) {
		wanted = true;
		// Within this event: the trigger's props are on the element before the pointer moves
		// on or leaves.
		flushSync();
		const handler = trigger?.[`on${event.type}`];
		if (typeof handler === 'function') handler(event);
	}

	// A finger opens no tooltip, so it brings none; nor does a focus that a script set.
	const pointed = (event: PointerEvent) => {
		if (event.pointerType !== 'touch') bring(event);
	};
	const focused = (event: FocusEvent) => {
		if (mayOpenTip()) bring(event);
	};
	/** What the element gets until they come. */
	const waiting = { onpointerenter: pointed, onpointermove: pointed, onfocus: focused };
</script>

{@render children(text ? (trigger ?? waiting) : {})}
{#if text && wanted}
	<Tooltip.Root>
		<Tooltip.Trigger {disabled}>
			{#snippet child({ props })}
				<TipProps props={quiet(props)} to={(next) => (trigger = next)} />
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content {side} class={className}>
			{text}
			<ShortcutKeys {shortcut} plain class="ml-1.5" />
		</Tooltip.Content>
	</Tooltip.Root>
{/if}
