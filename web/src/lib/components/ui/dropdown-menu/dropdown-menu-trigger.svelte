<script lang="ts">
	import { DropdownMenu as DropdownMenuPrimitive } from 'bits-ui';
	import { disabledWhen, withoutDisabled } from '#lib/disabled-when.ts';

	let {
		ref = $bindable(null),
		disabled = false,
		child: own,
		children,
		...restProps
	}: DropdownMenuPrimitive.TriggerProps = $props();
</script>

<DropdownMenuPrimitive.Trigger bind:ref data-slot="dropdown-menu-trigger" {disabled} {...restProps}>
	{#snippet child({ props })}
		{#if own}
			{@render own({ props })}
		{:else}
			<!-- For the library it is disabled; its element keeps the focus it has. -->
			<button {...withoutDisabled(props)} {@attach disabledWhen(disabled)}>
				{@render children?.()}
			</button>
		{/if}
	{/snippet}
</DropdownMenuPrimitive.Trigger>
