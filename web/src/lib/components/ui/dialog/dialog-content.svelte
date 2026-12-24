<script lang="ts" module>
	/** Whether the dialog shows its X: the head keeps the corner free for it. */
	export const CLOSE_BUTTON = Symbol('dialog close button');
</script>

<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import { setContext } from 'svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { Dialog as DialogPrimitive } from 'bits-ui';
	import XIcon from '@lucide/svelte/icons/x';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { keepOnToast } from '#lib/toasts.ts';
	import { DIALOG_PANEL } from '#lib/components/ui/layer-look.ts';
	import { cn, type WithoutChildrenOrChild } from '#lib/utils.ts';
	import * as Dialog from './index.js';
	import DialogPortal from './dialog-portal.svelte';
	import type { Snippet } from 'svelte';
	import type { ComponentProps } from 'svelte';

	let {
		ref = $bindable(null),
		class: className,
		portalProps,
		children,
		onInteractOutside,
		showCloseButton = true,
		size = 'sm',
		...restProps
	}: WithoutChildrenOrChild<DialogPrimitive.ContentProps> & {
		portalProps?: WithoutChildrenOrChild<ComponentProps<typeof DialogPortal>>;
		children: Snippet;
		showCloseButton?: boolean;
		/** The width from a phone on (web/DESIGN.md, "Dialogs"): 384, 512, 672 or 768 px. */
		size?: 'sm' | 'md' | 'lg' | 'xl';
	} = $props();

	setContext(CLOSE_BUTTON, () => showCloseButton);

	const WIDTHS = {
		sm: 'sm:max-w-sm',
		md: 'sm:max-w-lg',
		lg: 'sm:max-w-2xl',
		xl: 'sm:max-w-3xl'
	} as const;
</script>

<DialogPortal {...portalProps}>
	<Dialog.Overlay />
	<DialogPrimitive.Content
		bind:ref
		data-slot="dialog-content"
		class={cn(DIALOG_PANEL, WIDTHS[size], className)}
		{...restProps}
		onInteractOutside={keepOnToast(onInteractOutside)}
	>
		{@render children?.()}
		{#if showCloseButton}
			<DialogPrimitive.Close data-slot="dialog-close">
				{#snippet child({ props })}
					<Button variant="ghost" class="absolute top-2 right-2" size="icon-sm" {...props}>
						<XIcon />
						<span class="sr-only">{m.close()}</span>
					</Button>
				{/snippet}
			</DialogPrimitive.Close>
		{/if}
	</DialogPrimitive.Content>
</DialogPortal>
