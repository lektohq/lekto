<script lang="ts">
	import { Popover as PopoverPrimitive } from 'bits-ui';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';

	let {
		open = $bindable(false),
		onOpenChange,
		...restProps
	}: PopoverPrimitive.RootProps = $props();

	closesOnBack(
		() => open,
		() => {
			open = false;
			onOpenChange?.(false);
		}
	);
</script>

<PopoverPrimitive.Root bind:open {onOpenChange} {...restProps} />
