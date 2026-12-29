<script lang="ts">
	import { AlertDialog as AlertDialogPrimitive } from 'bits-ui';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';

	let {
		open = $bindable(false),
		onOpenChange,
		...restProps
	}: AlertDialogPrimitive.RootProps = $props();

	closesOnBack(
		() => open,
		() => {
			open = false;
			onOpenChange?.(false);
		}
	);
</script>

<AlertDialogPrimitive.Root bind:open {onOpenChange} {...restProps} />
