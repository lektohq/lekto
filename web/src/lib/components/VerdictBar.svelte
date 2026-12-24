<script lang="ts" module>
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';

	/** How many verdicts of each kind a field got (`/automation`, `/fields/{id}/values`). */
	export interface Verdicts {
		taken: number;
		accepted: number;
		corrected: number;
		added: number;
	}

	/** The kinds in the order of the bar, with their words in its legend. */
	export const VERDICT_KINDS: readonly { kind: keyof Verdicts; label: () => string }[] = [
		{ kind: 'taken', label: m.automation_verdict_taken },
		{ kind: 'accepted', label: m.automation_verdict_accepted },
		{ kind: 'corrected', label: m.automation_verdict_corrected },
		{ kind: 'added', label: m.automation_verdict_added }
	];

	/** How many verdicts there are, of every kind. */
	export function decidedIn(verdicts: Verdicts): number {
		return VERDICT_KINDS.reduce((sum, { kind }) => sum + verdicts[kind], 0);
	}

	/** The counts in words. */
	export function verdictCounts(verdicts: Verdicts): string {
		return m.automation_field_counts({
			taken: formatNumber(verdicts.taken),
			accepted: formatNumber(verdicts.accepted),
			corrected: formatNumber(verdicts.corrected),
			added: formatNumber(verdicts.added)
		});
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
	// page").
	let { verdicts, class: className }: { verdicts: Verdicts; class?: string } = $props();
</script>

<div
	role="img"
	aria-label={verdictCounts(verdicts)}
	class={cn('flex gap-0.5 overflow-hidden rounded-full', className)}
>
	{#each VERDICT_KINDS as { kind } (kind)}
		<div class={VERDICT_TONES[kind]} style:flex="{verdicts[kind]} 1 0"></div>
	{/each}
</div>
