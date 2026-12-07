<script lang="ts" module>
	/** How many verdicts of each kind a field got (`/automation`, `/fields/{id}/values`). */
	export interface Verdicts {
		taken: number;
		accepted: number;
		corrected: number;
		added: number;
	}

	/** The look of each kind, in the bar and in its legend. */
	export const VERDICT_TONES: Record<keyof Verdicts, string> = {
		taken: 'bg-chart-1',
		accepted: 'bg-lane-green ring-1 ring-lane-green-foreground/35 ring-inset',
		corrected: 'bg-chart-3',
		added: 'bg-lane-yellow ring-1 ring-lane-yellow-foreground/35 ring-inset'
	};
</script>

<script lang="ts">
	import { cn } from '#lib/utils.ts';

	// What people made of the values the automation read for a field, as one bar: taken over,
	// suggestion accepted, corrected, added, each as wide as its share (web/DESIGN.md, "System
	// page"). `label` says the counts in words.
	let {
		verdicts,
		label,
		class: className
	}: { verdicts: Verdicts; label: string; class?: string } = $props();

	const KINDS = ['taken', 'accepted', 'corrected', 'added'] as const;
</script>

<div
	role="img"
	aria-label={label}
	class={cn('flex gap-0.5 overflow-hidden rounded-full', className)}
>
	{#each KINDS as kind (kind)}
		<div class={VERDICT_TONES[kind]} style:flex="{verdicts[kind]} 1 0"></div>
	{/each}
</div>
