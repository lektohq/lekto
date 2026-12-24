<script lang="ts">
	import { Dialog as SheetPrimitive } from 'bits-ui';
	import { LAYER_OVERLAY } from '#lib/components/ui/layer-look.ts';
	import { cn } from '#lib/utils.ts';

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: SheetPrimitive.OverlayProps = $props();
</script>

<SheetPrimitive.Overlay
	bind:ref
	data-slot="sheet-overlay"
	class={cn(LAYER_OVERLAY, className)}
	{...restProps}
/>
