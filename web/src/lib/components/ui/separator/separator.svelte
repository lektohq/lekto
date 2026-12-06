<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import { Separator as SeparatorPrimitive } from 'bits-ui';
	import { cn } from '#lib/utils.ts';

	let {
		ref = $bindable(null),
		class: className,
		'data-slot': dataSlot = 'separator',
		orientation = 'horizontal',
		...restProps
	}: SeparatorPrimitive.RootProps = $props();
</script>

<SeparatorPrimitive.Root
	bind:ref
	data-slot={dataSlot}
	{orientation}
	class={cn(
		// Plain classes by orientation, not `data-[orientation=…]:` ones.
		'shrink-0 bg-border',
		orientation === 'vertical' ? 'w-px self-stretch' : 'h-px w-full',
		className
	)}
	{...restProps}
/>
