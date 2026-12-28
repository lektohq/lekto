<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import { Switch as SwitchPrimitive } from 'bits-ui';
	import { disabledWhen, withoutDisabled } from '#lib/disabled-when.ts';
	import { cn, type WithoutChildrenOrChild } from '#lib/utils.ts';

	let {
		ref = $bindable(null),
		class: className,
		checked = $bindable(false),
		size = 'default',
		disabled = false,
		...restProps
	}: WithoutChildrenOrChild<SwitchPrimitive.RootProps> & {
		size?: 'sm' | 'default';
	} = $props();
</script>

<SwitchPrimitive.Root
	bind:ref
	bind:checked
	data-slot="switch"
	data-size={size}
	class={cn(
		'peer group/switch relative inline-flex shrink-0 items-center rounded-full border border-transparent transition-[color,background-color,border-color,box-shadow] group-has-[:focus-visible]/field-label:border-transparent group-has-[:focus-visible]/field-label:ring-0 after:absolute after:-inset-x-3 after:-inset-y-3.5 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-hidden aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20 data-[disabled]:cursor-not-allowed data-[disabled]:opacity-50 data-[size=default]:h-[18.4px] data-[size=default]:w-[32px] data-[size=sm]:h-[14px] data-[size=sm]:w-[24px] data-[state=checked]:bg-primary data-[state=unchecked]:bg-input dark:aria-invalid:border-destructive/50 dark:aria-invalid:ring-destructive/40 dark:data-[state=unchecked]:bg-input/80',
		className
	)}
	{disabled}
	{...restProps}
>
	{#snippet child({ props })}
		<!-- For the library it is disabled; its element keeps the focus it has. -->
		<button {...withoutDisabled(props)} {@attach disabledWhen(disabled)}>
			<SwitchPrimitive.Thumb
				data-slot="switch-thumb"
				class={cn(
					// The transparent edge shows in a contrast theme (`forced-colors`); there the knob,
					// left or right, tells off from on.
					'pointer-events-none block rounded-full border border-transparent bg-background ring-0 group-data-[size=default]/switch:size-4 group-data-[size=sm]/switch:size-3 group-data-[size=default]/switch:data-[state=checked]:translate-x-[calc(100%_-_2px)] group-data-[size=sm]/switch:data-[state=checked]:translate-x-[calc(100%_-_2px)] group-data-[size=default]/switch:data-[state=unchecked]:translate-x-0 group-data-[size=sm]/switch:data-[state=unchecked]:translate-x-0 motion-safe:transition-transform dark:data-[state=checked]:bg-primary-foreground dark:data-[state=unchecked]:bg-foreground',
					'rtl:data-[state=checked]:translate-x-[calc(-100%)]'
				)}
			/>
		</button>
	{/snippet}
</SwitchPrimitive.Root>
