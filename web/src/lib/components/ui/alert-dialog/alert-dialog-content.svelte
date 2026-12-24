<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import { AlertDialog as AlertDialogPrimitive } from 'bits-ui';
	import { DIALOG_PANEL } from '#lib/components/ui/layer-look.ts';
	import { cn, type WithoutChild, type WithoutChildrenOrChild } from '#lib/utils.ts';
	import AlertDialogOverlay from './alert-dialog-overlay.svelte';
	import AlertDialogPortal from './alert-dialog-portal.svelte';
	import type { ComponentProps } from 'svelte';

	let {
		ref = $bindable(null),
		class: className,
		size = 'md',
		portalProps,
		...restProps
	}: WithoutChild<AlertDialogPrimitive.ContentProps> & {
		/** The one width of a question before an action (web/DESIGN.md, "Dialogs"). */
		size?: 'md';
		portalProps?: WithoutChildrenOrChild<ComponentProps<typeof AlertDialogPortal>>;
	} = $props();
</script>

<AlertDialogPortal {...portalProps}>
	<AlertDialogOverlay />
	<AlertDialogPrimitive.Content
		bind:ref
		data-slot="alert-dialog-content"
		data-size={size}
		class={cn('group/alert-dialog-content data-[size=md]:sm:max-w-lg', DIALOG_PANEL, className)}
		{...restProps}
	/>
</AlertDialogPortal>
