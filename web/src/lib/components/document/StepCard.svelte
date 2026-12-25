<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { stepLook } from '#lib/step-look.ts';
	import { STEP_CARD, STEP_LIT, TONE_RING, TONE_TEXT } from '#lib/tones.ts';
	import type { Step } from '#lib/steps.ts';
	import { cn } from '#lib/utils.ts';

	// One step of a run as a card: its state by icon and word (not by
	// colour alone), its name, how long it took, what it found in one line, and whether it is
	// an earlier run's. A button: it opens the step's details (`controls`, named while open).
	// In a narrow card (below 15.5rem inside: a column of the steps on a laptop, two cards side
	// by side on a phone) the state and the time go below the name, which keeps the width.
	// Pointed at or focused, it tells the band (`onhighlight`); lit up (`highlighted`) while its
	// segment in the band is.
	let {
		step,
		summary,
		duration,
		expanded,
		controls,
		highlighted = false,
		onhighlight,
		onclick
	}: {
		step: Step;
		summary: string | null;
		duration: string | null;
		expanded: boolean;
		controls: string;
		/** Its segment in the band is pointed at or focused. */
		highlighted?: boolean;
		onhighlight?: (on: boolean) => void;
		onclick: () => void;
	} = $props();

	const look = $derived(stepLook(step.state));
	const carried = $derived(step.done.from);
	// The ring of the open card: a problem's in its colour, the others' in the accent.
	const ring = $derived(
		look.tone === 'red' || look.tone === 'yellow' ? TONE_RING[look.tone] : TONE_RING.primary
	);
</script>

<button
	type="button"
	data-node={step.node}
	data-status={step.state?.status ?? 'not_run'}
	aria-expanded={expanded}
	aria-controls={expanded ? controls : undefined}
	data-highlighted={highlighted ? '' : undefined}
	{onclick}
	onmouseenter={() => onhighlight?.(true)}
	onmouseleave={() => onhighlight?.(false)}
	onfocus={() => onhighlight?.(true)}
	onblur={() => onhighlight?.(false)}
	class={cn(
		'flex w-full min-w-0 flex-col gap-1 rounded-2xl border px-3 py-2.5 text-left transition-colors max-sm:min-h-11 max-sm:justify-center',
		STEP_CARD[look.tone],
		expanded && ['ring-2', ring],
		highlighted && !expanded && STEP_LIT[look.tone]
	)}
>
	<!-- The card's width decides where state and time stand (`@container`). -->
	<span class="@container flex w-full min-w-0 flex-col gap-1">
		<span class="flex w-full min-w-0 items-start gap-2">
			<look.icon
				class={cn(
					'mt-0.5 size-4 shrink-0',
					TONE_TEXT[look.tone],
					look.spin && 'motion-safe:animate-spin',
					carried !== null && 'opacity-60'
				)}
				aria-hidden="true"
				strokeWidth={2.2}
			/>
			<span
				class={cn(
					'min-w-0 text-sm leading-snug font-semibold wrap-break-word hyphens-auto',
					carried !== null && 'text-muted-foreground'
				)}
			>
				{NODE_LABELS[step.node]()}
			</span>
			{#if look.tone !== 'green'}
				<span class={cn('mt-px hidden shrink-0 text-xs @[15.5rem]:inline', TONE_TEXT[look.tone])}>
					{look.label}
				</span>
			{/if}
			<span
				class="mt-px ml-auto hidden shrink-0 text-xs whitespace-nowrap text-muted-foreground tabular-nums @[15.5rem]:inline"
			>
				{duration ?? ''}
			</span>
		</span>
		{#if duration || look.tone !== 'green'}
			<span class="flex min-w-0 flex-wrap gap-x-2 pl-6 text-xs @[15.5rem]:hidden">
				{#if look.tone !== 'green'}<span
						class={cn('min-w-0 wrap-break-word hyphens-auto', TONE_TEXT[look.tone])}
					>
						{look.label}
					</span>{/if}
				{#if duration}
					<span class="whitespace-nowrap text-muted-foreground tabular-nums">{duration}</span>
				{/if}
			</span>
		{/if}
	</span>
	{#if summary || carried !== null}
		<span class="pl-6 text-xs leading-snug wrap-break-word hyphens-auto text-muted-foreground">
			{[carried !== null ? m.log_from_run({ run: carried }) : null, summary]
				.filter(Boolean)
				.join(' · ')}
		</span>
	{/if}
</button>
