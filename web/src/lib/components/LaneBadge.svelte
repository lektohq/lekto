<script lang="ts" module>
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import Clock from '@lucide/svelte/icons/clock';
	import OctagonX from '@lucide/svelte/icons/octagon-x';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';

	/** The icon of each lane, and of a document that has none yet (`running`). */
	export const LANE_ICONS = {
		green: CircleCheck,
		yellow: TriangleAlert,
		red: OctagonX,
		running: Clock
	};
</script>

<script lang="ts">
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { laneTone, type Lane } from '#lib/tones.ts';

	// A document's lane as a badge in its tone, with icon and word. A document without a lane is
	// still being processed.
	let {
		lane,
		size = 'lg',
		class: className = ''
	}: { lane: Lane | null; size?: 'md' | 'lg'; class?: string } = $props();

	const LABELS = {
		green: m.lane_green,
		yellow: m.lane_yellow,
		red: m.lane_red,
		running: m.lane_running
	};

	const key = $derived(lane ?? 'running');
	const Icon = $derived(LANE_ICONS[key]);
</script>

<Badge data-lane={lane ?? 'running'} variant={laneTone(lane)} {size} class={className}>
	<Icon aria-hidden="true" strokeWidth={2.2} />
	{LABELS[key]()}
</Badge>
