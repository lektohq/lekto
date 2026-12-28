<script lang="ts">
	import { Dialog as SheetPrimitive } from 'bits-ui';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';

	let {
		open = $bindable(false),
		onOpenChange,
		byEntry = false,
		...restProps
	}: SheetPrimitive.RootProps & {
		/** It stands in a history entry of its own, which the step back leaves and so closes it. */
		byEntry?: boolean;
	} = $props();

	closesOnBack(
		() => open,
		() => {
			open = false;
			onOpenChange?.(false);
		},
		() => byEntry
	);
</script>

<SheetPrimitive.Root bind:open {onOpenChange} {...restProps} />
