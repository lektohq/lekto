<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	/** The id of a command's list, which its search field controls (WCAG 4.1.2). */
	export const COMMAND_LIST = Symbol('command list');
</script>

<script lang="ts">
	import { setContext } from 'svelte';
	import { cn } from '#lib/utils.ts';
	import { Command as CommandPrimitive } from 'bits-ui';

	export type CommandRootApi = CommandPrimitive.Root;

	// No scroll to the first item as the list mounts; arrows and typing still scroll.

	let {
		api = $bindable(null),
		ref = $bindable(null),
		value = $bindable(''),
		class: className,
		disableInitialScroll = true,
		...restProps
	}: CommandPrimitive.RootProps & {
		api?: CommandRootApi | null;
	} = $props();

	const uid = $props.id();
	setContext(COMMAND_LIST, `${uid}-list`);
</script>

<CommandPrimitive.Root
	bind:this={api}
	bind:value
	bind:ref
	{disableInitialScroll}
	data-slot="command"
	class={cn(
		'flex h-full w-full flex-col overflow-hidden rounded-md bg-popover text-popover-foreground max-sm:min-h-0 max-sm:flex-1',
		className
	)}
	{...restProps}
/>
