<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { disabledWhen } from '#lib/disabled-when.ts';
	import { cn } from '#lib/utils.ts';

	// The ✕ of a removable chip, the one for `Chip` and `TagChip` (web/DESIGN.md, "Chips"): round
	// inside the pill, clear of its edge, 24 px in `md`, 16 px in `sm` with 3 px all round. Its tap
	// reaches beyond its edges on the right and above and below, as far in both sizes; with
	// `overName` on a phone also over the end of the name, 44 px wide (web/DESIGN.md, "Touch
	// targets"), never over a name that is a target itself.
	let {
		size = 'md',
		overName = true,
		busy = false,
		label,
		onclick
	}: {
		size?: 'sm' | 'md';
		overName?: boolean;
		/** Its action runs: it waits in its place, with the focus it has. */
		busy?: boolean;
		label: string;
		onclick: () => void;
	} = $props();
</script>

<button
	type="button"
	class={cn(
		'relative grid shrink-0 place-items-center rounded-full opacity-70 after:absolute after:left-0 hover:bg-background hover:opacity-100',
		size === 'sm'
			? cn('size-4 after:-inset-y-3.5 after:-right-3.5', overName && 'max-sm:after:-left-3.5')
			: cn('size-6 after:-inset-y-2.5 after:-right-2.5', overName && 'max-sm:after:-left-2.5')
	)}
	aria-label={label}
	{onclick}
	{@attach disabledWhen(false, busy)}
>
	<X class={size === 'sm' ? 'size-3' : 'size-3.5'} aria-hidden="true" />
</button>
