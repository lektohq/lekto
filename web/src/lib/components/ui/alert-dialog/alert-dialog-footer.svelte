<script lang="ts">
	import { DIALOG_FOOTER } from '#lib/components/ui/layer-look.ts';
	import { cn, type WithElementRef } from '#lib/utils.ts';
	import type { HTMLAttributes } from 'svelte/elements';

	let {
		ref = $bindable(null),
		class: className,
		children,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLDivElement>> = $props();
</script>

<div
	bind:this={ref}
	data-slot="alert-dialog-footer"
	class={cn(DIALOG_FOOTER, className)}
	{...restProps}
>
	{@render children?.()}
</div>
