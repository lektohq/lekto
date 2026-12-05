<script lang="ts" module>
	type T = unknown;
</script>

<script lang="ts" generics="T = never">
	import { Tooltip as TooltipPrimitive } from 'bits-ui';
	import { mayOpenTip } from '#lib/tips.svelte.ts';

	// The trigger of a tooltip. A focus that may not open it (a script set it, as the arrow keys
	// of a picker do, or a dialog or the Beam handed it back: `tips.svelte.ts`) never reaches
	// bits-ui: it would note the tooltip as opened by the focus though it stayed closed, and a
	// pointer that opened it later could no longer close it by leaving.
	let {
		ref = $bindable(null),
		onfocus,
		child: element,
		children,
		...restProps
	}: TooltipPrimitive.TriggerProps<T> = $props();

	/** The trigger's props, its focus only for a tooltip that may open. */
	function byTab(props: Record<string, unknown>): Record<string, unknown> {
		const open = props.onfocus as ((event: FocusEvent) => void) | undefined;
		return {
			...props,
			onfocus: (event: FocusEvent & { currentTarget: EventTarget & HTMLButtonElement }) => {
				onfocus?.(event);
				if (mayOpenTip()) open?.(event);
			}
		};
	}
</script>

<TooltipPrimitive.Trigger bind:ref {...restProps}>
	{#snippet child({ props })}
		{#if element}
			{@render element({ props: byTab(props) })}
		{:else}
			<button {...byTab(props)}>{@render children?.()}</button>
		{/if}
	{/snippet}
</TooltipPrimitive.Trigger>
