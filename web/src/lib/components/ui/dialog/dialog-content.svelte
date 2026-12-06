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
	import { inToast } from '#lib/toasts.ts';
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
		class={cn(
			// Centred on a phone; from `sm` on the top stands fixed and the dialog grows downward only.
			'fixed top-1/2 left-1/2 z-50 grid max-h-[calc(100dvh_-_2rem)] w-full max-w-[calc(100%_-_2rem)] -translate-x-1/2 -translate-y-1/2 grid-cols-1 gap-4 overflow-y-auto overscroll-contain rounded-2xl border bg-popover p-5 text-sm text-popover-foreground shadow-lg duration-100 outline-none data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-safe:data-[state=closed]:zoom-out-95 motion-safe:data-[state=open]:zoom-in-95 sm:top-(--dialog-top) sm:max-h-(--dialog-max-height) sm:origin-top sm:translate-y-0',
			WIDTHS[size],
			className
		)}
		{...restProps}
		onInteractOutside={(event) => {
			// A tap on a toast above is none on the page behind: the layer stays.
			if (inToast(event.target)) event.preventDefault();
			else onInteractOutside?.(event);
		}}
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
