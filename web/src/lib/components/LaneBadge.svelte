<script lang="ts" module>
	import { m } from '#lib/paraglide/messages.js';
	import { laneTone, TONE_ICONS, type Lane } from '#lib/tones.ts';

	/** The word of each lane, and of a document that has none yet (`running`). */
	export const LANE_LABELS: Record<Lane | 'running', () => string> = {
		green: m.lane_green,
		yellow: m.lane_yellow,
		red: m.lane_red,
		running: m.lane_running
	};
</script>

<script lang="ts">
	import { Badge } from '#lib/components/ui/badge/index.ts';

	// A document's lane as a badge in its tone, with icon and word. A document without a lane is
	// still being processed.
	let {
		lane,
		size = 'lg',
		class: className = ''
	}: { lane: Lane | null; size?: 'md' | 'lg'; class?: string } = $props();

	const key = $derived(lane ?? 'running');
	const Icon = $derived(TONE_ICONS[key]);
</script>

<Badge data-lane={lane ?? 'running'} variant={laneTone(lane)} {size} class={className}>
	<Icon aria-hidden="true" strokeWidth={2.2} />
	{LANE_LABELS[key]()}
</Badge>
