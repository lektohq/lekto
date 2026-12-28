<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import Info from '@lucide/svelte/icons/info';
	import { Popover } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { closesOnBack } from '#lib/open-layers.svelte.ts';
	import { hideTip, mayOpenTip, showTip } from '#lib/tips.svelte.ts';
	import { cn } from '#lib/utils.ts';

	// An info button and what it explains in a dark box beside it, for every info icon of the UI
	// (field help, token figures, where a value comes from). The box lies in a layer over the page
	// and keeps inside the window, turning to the side with room: never cut off by a column or the
	// window. It opens while the mouse is over the button or the box (so links in
	// it can be followed) and on a click, a tap or Enter; Escape or a click elsewhere closes it.
	// Opened by hand, the focus goes into the box and comes back from it; on hover it stays where it
	// is. The button is the info icon, or with `trigger` what stands there, styled by `buttonClass`.
	// It is no `button` element: a `fieldset` that is off (a dialog one may only read) would
	// switch it off too.
	let {
		label,
		id,
		size = 'md',
		class: className = '',
		trigger,
		buttonClass = '',
		children
	}: {
		/** The button's name ("About groups"). */
		label: string;
		id?: string;
		size?: 'sm' | 'md';
		/** The width of the box. */
		class?: string;
		/** The button's content instead of the info icon. */
		trigger?: Snippet;
		/** The button's look with `trigger`; `data-open` marks it while the box is open. */
		buttonClass?: string;
		children: Snippet;
	} = $props();

	let open = $state(false);
	// Opened by a click or a key, not by the mouse passing.
	let byHand = $state(false);
	let button = $state<HTMLElement | null>(null);
	let timer: ReturnType<typeof setTimeout> | undefined;
	// Back closes it where a person opened it, not where the mouse passes.
	closesOnBack(
		() => open && byHand,
		() => (open = false)
	);

	// One box of help at a time (`tips.svelte.ts`): opening closes a tooltip or another info tip,
	// and one of them opening closes this box.
	const tip = {
		close: () => {
			clearTimeout(timer);
			open = false;
		}
	};
	$effect(() => {
		if (open) showTip(tip);
		else hideTip(tip);
	});
	$effect(() => () => hideTip(tip));

	function enter(event: PointerEvent) {
		// Not under a pointer resting after a click (`tips.svelte.ts`).
		if (event.pointerType !== 'mouse' || !mayOpenTip()) return;
		clearTimeout(timer);
		if (!open) {
			byHand = false;
			open = true;
		}
	}

	function leave(event: PointerEvent) {
		if (event.pointerType !== 'mouse' || byHand) return;
		clearTimeout(timer);
		// Time to cross the gap between the button and the box.
		timer = setTimeout(() => (open = false), 150);
	}

	function click() {
		clearTimeout(timer);
		if (open && byHand) {
			open = false;
			return;
		}
		byHand = true;
		open = true;
	}

	function keydown(event: KeyboardEvent) {
		if (event.key !== 'Enter' && event.key !== ' ') return;
		event.preventDefault(); // the space bar would scroll the page
		click();
	}
</script>

<span
	bind:this={button}
	role="button"
	tabindex="0"
	data-help
	aria-label={label}
	aria-expanded={open}
	aria-controls={open ? id : undefined}
	onpointerenter={enter}
	onpointerleave={leave}
	onclick={click}
	onkeydown={keydown}
	data-open={open || undefined}
	class={cn(
		'shrink-0 cursor-default rounded-full transition-colors select-none',
		trigger
			? buttonClass
			: cn(
					// A finger's tap on a phone reaches beyond the small icon.
					'relative grid place-items-center text-muted-foreground after:absolute after:-inset-2.5 hover:text-foreground',
					size === 'sm' ? 'size-6' : 'size-7',
					open && 'bg-secondary text-foreground'
				)
	)}
>
	{#if trigger}
		{@render trigger()}
	{:else}
		<Info class={size === 'sm' ? 'size-3.5' : 'size-4'} aria-hidden="true" />
	{/if}
</span>
<Popover.Root bind:open>
	<Popover.Portal>
		<Popover.Content
			{id}
			aria-label={label}
			data-info-tip
			customAnchor={button}
			side="bottom"
			sideOffset={6}
			collisionPadding={8}
			trapFocus={byHand}
			onOpenAutoFocus={(event) => byHand || event.preventDefault()}
			onCloseAutoFocus={(event) => event.preventDefault()}
			onInteractOutside={(event) => {
				// The button toggles itself.
				if (button?.contains(event.target as Node)) event.preventDefault();
			}}
			onpointerenter={enter}
			onpointerleave={leave}
			class={cn(
				// Gone the moment it closes, not a frame later beside the next box.
				'z-50 max-h-(--bits-popover-content-available-height) max-w-[calc(100vw-1rem)] overflow-y-auto rounded-xl bg-foreground px-3.5 py-3 text-meta leading-normal text-background shadow-lg outline-none data-[state=closed]:hidden',
				className
			)}
		>
			{@render children()}
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
