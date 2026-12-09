<script lang="ts">
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import OctagonX from '@lucide/svelte/icons/octagon-x';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import type { StatusTone } from '#lib/intake-channels.ts';

	// The state of an intake channel's runs as a badge, in its row and in the head of its page:
	// working and failing with their icon, "not run yet" a plain fact (web/DESIGN.md, "Badges").
	let { status }: { status: { tone: StatusTone; label: string } } = $props();

	const ICONS: Partial<Record<StatusTone, typeof CircleCheck>> = {
		green: CircleCheck,
		red: OctagonX
	};
</script>

<StatusBadge tone={status.tone} label={status.label} icon={ICONS[status.tone]} />
