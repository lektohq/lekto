<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import type { VariantProps } from 'tailwind-variants';
	import { tv } from '#lib/tailwind.ts';
	import { TONE_EDGE, TONE_FILL, type Tone } from '#lib/tones.ts';

	// The title and the description in the tone's text colour alike.
	const admonition = (tone: Tone) =>
		`${TONE_FILL[tone]} ${TONE_EDGE[tone]} *:data-[slot=alert-description]:text-current`;

	export const alertVariants = tv({
		base: "grid gap-0.5 rounded-xl border px-3.5 py-3 text-left text-sm has-[>svg]:grid-cols-[auto_1fr] has-[>svg]:gap-x-2.5 *:[svg]:row-span-2 *:[svg]:translate-y-0.5 *:[svg]:text-current *:[svg:not([class*='size-'])]:size-4 group/alert relative w-full",
		variants: {
			variant: {
				default: 'bg-card text-card-foreground',
				// Admonitions, each with its icon. A tip is blue.
				note: admonition('note'),
				tip: admonition('note'),
				warning: admonition('yellow'),
				caution: admonition('red')
			}
		},
		defaultVariants: {
			variant: 'default'
		}
	});

	export type AlertVariant = VariantProps<typeof alertVariants>['variant'];
</script>

<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import Lightbulb from '@lucide/svelte/icons/lightbulb';
	import OctagonAlert from '@lucide/svelte/icons/octagon-exclamation-point';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import { cn, type WithElementRef } from '#lib/utils.ts';
	import type { HTMLAttributes } from 'svelte/elements';

	// The admonitions bring their icon.
	const ICONS = { note: Info, tip: Lightbulb, warning: TriangleAlert, caution: OctagonAlert };
	// Only what warns is read out at once.
	const ALARMS: readonly AlertVariant[] = ['warning', 'caution'];

	let {
		ref = $bindable(null),
		class: className,
		variant = 'default',
		children,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLDivElement>> & {
		variant?: AlertVariant;
	} = $props();
</script>

<div
	bind:this={ref}
	data-slot="alert"
	role={ALARMS.includes(variant) ? 'alert' : 'note'}
	class={cn(alertVariants({ variant }), className)}
	{...restProps}
>
	{#if variant && variant in ICONS}
		{const Icon = $derived(ICONS[variant as keyof typeof ICONS])}
		<Icon aria-hidden="true" />
	{/if}
	{@render children?.()}
</div>
