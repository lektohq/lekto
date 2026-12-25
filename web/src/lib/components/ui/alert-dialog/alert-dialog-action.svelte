<script lang="ts">
	import { AlertDialog as AlertDialogPrimitive } from 'bits-ui';
	import { Button, type ButtonVariant, type ButtonSize } from '#lib/components/ui/button/index.ts';
	import type { WithoutChild } from '#lib/utils.ts';

	let {
		ref = $bindable(null),
		class: className,
		variant = 'default',
		size = 'default',
		disabled = false,
		busy = false,
		children,
		...restProps
	}: WithoutChild<AlertDialogPrimitive.ActionProps> & {
		variant?: ButtonVariant;
		size?: ButtonSize;
		/** The action runs: held, with the focus it has (`Button`). */
		busy?: boolean;
	} = $props();
</script>

<AlertDialogPrimitive.Action
	bind:ref
	data-slot="alert-dialog-action"
	disabled={disabled || busy}
	{...restProps}
>
	{#snippet child({ props })}
		<Button {...props} {variant} {size} {disabled} {busy} class={className}>
			{@render children?.()}
		</Button>
	{/snippet}
</AlertDialogPrimitive.Action>
