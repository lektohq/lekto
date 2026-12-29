<script lang="ts">
	import { Dialog as DialogPrimitive } from 'bits-ui';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';

	let {
		open = $bindable(false),
		onOpenChange,
		byEntry = false,
		...restProps
	}: DialogPrimitive.RootProps & {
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

<DialogPrimitive.Root bind:open {onOpenChange} {...restProps} />
