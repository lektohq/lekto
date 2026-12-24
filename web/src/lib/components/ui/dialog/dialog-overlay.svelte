<script lang="ts">
	import { Dialog as DialogPrimitive } from 'bits-ui';
	import { LAYER_OVERLAY } from '#lib/components/ui/layer-look.ts';
	import { cn } from '#lib/utils.ts';

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: DialogPrimitive.OverlayProps = $props();
</script>

<DialogPrimitive.Overlay
	bind:ref
	data-slot="dialog-overlay"
	class={cn(LAYER_OVERLAY, className)}
	{...restProps}
/>
