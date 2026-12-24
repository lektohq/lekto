<script lang="ts">
	import type CircleCheck from '@lucide/svelte/icons/circle-check';
	import type { ComponentProps } from 'svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { TONE_ICONS } from '#lib/tones.ts';
	import { own } from '#lib/utils.ts';

	// A state as a badge in its tone, with its word and the icon of the tone (`TONE_ICONS`;
	// web/DESIGN.md, "Badges": state is never colour alone; a plain fact such as "not fetched
	// yet" has no icon), or with an `icon` of its own.
	let {
		tone,
		label,
		icon,
		size = 'sm',
		class: className = ''
	}: {
		tone: ComponentProps<typeof Badge>['variant'];
		label: string;
		icon?: typeof CircleCheck;
		size?: ComponentProps<typeof Badge>['size'];
		class?: string;
	} = $props();

	const Icon = $derived(icon ?? own<typeof CircleCheck>(TONE_ICONS, tone ?? ''));
</script>

<Badge variant={tone} {size} class={className}>
	{#if Icon}<Icon aria-hidden="true" strokeWidth={2.2} />{/if}
	{label}
</Badge>
