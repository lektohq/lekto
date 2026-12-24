<script lang="ts">
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import type { StatusTone } from '#lib/intake-channels.ts';

	// The state of an intake channel's runs as a badge, in its row and in the head of its page:
	// working and failing with their icon, "not run yet" a plain fact (web/DESIGN.md, "Badges").
	let { status }: { status: { tone: StatusTone; label: string } } = $props();
</script>

<StatusBadge tone={status.tone} label={status.label} />
