<script lang="ts">
	import { DropdownMenu as DropdownMenuPrimitive } from 'bits-ui';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';

	let {
		open = $bindable(false),
		onOpenChange,
		...restProps
	}: DropdownMenuPrimitive.RootProps = $props();

	closesOnBack(
		() => open,
		() => {
			open = false;
			onOpenChange?.(false);
		}
	);
</script>

<DropdownMenuPrimitive.Root bind:open {onOpenChange} {...restProps} />
