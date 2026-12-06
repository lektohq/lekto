<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import type { HTMLLabelAttributes } from 'svelte/elements';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import PageImage from '#lib/components/pages/PageImage.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import { cn } from '#lib/utils.ts';

	// A page of a stack to edit (web/DESIGN.md, "Page tile"): the paper of the page in a square,
	// turned as it will be, its place below ("Seite 3"), and its box at the top left. The tile
	// is the label of its box: a click or a tap anywhere chooses it, and the box is the tab stop
	// of the grid it stands in (`tabindex`, roving). Chosen, it has the chosen look of "Choosing
	// many". `ghost`: it is being moved, shown at half strength meanwhile. The grid owns the
	// choice: a click, a tap or Space calls `onchoose` (with Shift held: up to here). `mark`: the
	// letter of the document the page comes from in a merge, at the top right (an `outline`
	// badge, not a colour); `name` then tells the box which one ("Seite 3, aus „…“"). With
	// `onview` its place below shows it in the Beam (`BeamTitle`).
	let {
		image: src,
		rotate = 0,
		label,
		chosen = false,
		ghost = false,
		tabindex = -1,
		mark = undefined,
		name = undefined,
		onchoose,
		onview,
		onkeydown,
		onfocus,
		...rest
	}: Omit<HTMLLabelAttributes, 'onkeydown' | 'onfocus'> & {
		image: string;
		rotate?: 0 | 90 | 180 | 270;
		/** The place on the stack, "Seite 3"; also the box's name. */
		label: string;
		chosen?: boolean;
		ghost?: boolean;
		tabindex?: number;
		mark?: string;
		/** The box's name where it says more than `label`. */
		name?: string;
		/** Chosen or let go; `range`: with Shift, up to here. */
		onchoose: (range: boolean) => void;
		/** Show the page in the Beam: its place below becomes the eye and its name, which the
		 * keyboard reaches by a key of the grid, not by Tab. */
		onview?: () => void;
		onkeydown?: (event: KeyboardEvent) => void;
		onfocus?: () => void;
	} = $props();

	// A click on the tile reaches the box as a click of its own, without the keys held.
	let shift = false;

	// The class names in full.
	const TURNED = { 0: '', 90: 'rotate-90', 180: 'rotate-180', 270: '-rotate-90' } as const;
</script>

<label
	{...rest}
	data-page-tile
	onclickcapture={(event) => {
		shift = event.shiftKey;
	}}
	class={cn(
		'flex w-32 cursor-pointer touch-manipulation flex-col gap-1.5 rounded-xl border bg-card p-2 select-none',
		chosen && 'border-primary bg-panel',
		ghost && 'opacity-50',
		rest.class
	)}
>
	<span class="relative flex size-28 items-center justify-center">
		<PageImage
			{src}
			class={cn(
				'pointer-events-none max-h-full max-w-full bg-card shadow-sm transition-transform motion-reduce:transition-none',
				TURNED[rotate]
			)}
		/>
		<ChoiceBox
			checked={chosen}
			aria-label={name ?? label}
			{tabindex}
			class="absolute top-0 left-0"
			onclick={(event) => {
				// The grid decides what is chosen (a range with Shift), not the box itself; the box
				// is set again after the event.
				event.preventDefault();
				const box = event.currentTarget;
				onchoose(event.shiftKey || shift);
				shift = false;
				setTimeout(() => (box.checked = chosen));
			}}
			{onkeydown}
			{onfocus}
		/>
		{#if mark}
			<Badge
				variant="outline"
				class="absolute top-0 right-0 bg-card font-semibold"
				aria-hidden="true"
			>
				{mark}
			</Badge>
		{/if}
	</span>
	{#if onview}
		<BeamTitle title={label} tabindex={-1} class="self-center text-meta" {onview} />
	{:else}
		<span class="text-center text-meta text-muted-foreground">{label}</span>
	{/if}
</label>
