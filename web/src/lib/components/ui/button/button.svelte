<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
	import type { VariantProps } from 'tailwind-variants';
	import { disabledWhen } from '#lib/disabled-when.ts';
	import { tv } from '#lib/tailwind.ts';
	import { cn, type WithElementRef } from '#lib/utils.ts';
	import type { HTMLAnchorAttributes, HTMLButtonAttributes } from 'svelte/elements';

	const SM =
		"relative h-8 gap-1 rounded-lg px-2.5 text-meta max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-1.5 in-data-[slot=button-group]:rounded-lg [&_svg:not([class*='size-'])]:size-3.5";

	export const buttonVariants = tv({
		base: "focus-visible:border-ring aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40 aria-invalid:border-destructive dark:aria-invalid:border-destructive/50 rounded-xl border border-transparent bg-clip-padding text-sm font-medium aria-invalid:ring-3 active:not-aria-[haspopup]:translate-y-px [&_svg:not([class*='size-'])]:size-4 group/button inline-flex shrink-0 items-center justify-center whitespace-nowrap transition-all select-none disabled:pointer-events-none disabled:opacity-50 aria-disabled:cursor-default aria-disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0",
		variants: {
			variant: {
				default:
					'bg-primary text-primary-foreground hover:bg-[color-mix(in_oklch,var(--primary),var(--foreground)_15%)]',
				outline:
					'border-border bg-background hover:bg-muted hover:text-foreground dark:bg-input/30 dark:border-input dark:hover:bg-input/50 aria-expanded:bg-muted aria-expanded:text-foreground',
				secondary:
					'bg-secondary text-secondary-foreground hover:bg-[color-mix(in_oklch,var(--secondary),var(--foreground)_5%)] aria-expanded:bg-secondary aria-expanded:text-secondary-foreground',
				ghost:
					'hover:bg-muted hover:text-foreground dark:hover:bg-muted/50 aria-expanded:bg-muted aria-expanded:text-foreground',
				destructive:
					'bg-destructive/10 hover:bg-destructive/20 focus-visible:ring-destructive/20 dark:focus-visible:ring-destructive/40 text-destructive focus-visible:border-destructive/40',
				link: 'font-medium text-brand underline-offset-4 hover:underline'
			},
			size: {
				// On a phone every button takes a finger's 44 pixels (web/DESIGN.md, "Touch targets"):
				// the default ones grow, the small ones get a larger invisible hit area.
				default: 'h-10 gap-2 px-4 max-sm:h-11',
				sm: SM,
				/** `sm` whose word is for a screen reader on a phone (`max-sm:sr-only`): there its icon
				 * alone, 44 px wide. */
				'sm-phone-icon': `${SM} max-sm:w-11 max-sm:px-0`,
				lg: 'h-12 gap-2 px-5 text-md font-semibold',
				icon: 'size-10 max-sm:size-11',
				'icon-sm':
					'relative size-8 rounded-lg max-sm:after:absolute max-sm:after:-inset-1.5 in-data-[slot=button-group]:rounded-lg',
				/** An action of a phone's selection bar of four or more: its icon over its word. */
				stack: "h-14 flex-col gap-1 px-1 text-xs [&_svg:not([class*='size-'])]:size-4.5",
				/** A text action beside a value, outside running text (`link`): no padding, 24 px high and
				 * at least 44 px each way on a phone. */
				inline: 'h-auto min-h-6 gap-1 p-0 max-sm:min-h-11 max-sm:min-w-11',
				/** A word in running text (`link`, in a `p`): no height, no padding. */
				text: 'h-auto gap-1 p-0'
			}
		},
		defaultVariants: {
			variant: 'default',
			size: 'default'
		}
	});

	export type ButtonVariant = VariantProps<typeof buttonVariants>['variant'];
	export type ButtonSize = VariantProps<typeof buttonVariants>['size'];

	export type ButtonProps = WithElementRef<HTMLButtonAttributes> &
		WithElementRef<HTMLAnchorAttributes> & {
			variant?: ButtonVariant;
			size?: ButtonSize;
			/** Its action runs: it is held and looks so, but keeps the focus (web/DESIGN.md,
			 * "Footers"). */
			busy?: boolean;
		};
</script>

<script lang="ts">
	let {
		class: className,
		variant = 'default',
		size = 'default',
		ref = $bindable(null),
		href = undefined,
		type = 'button',
		disabled,
		busy = false,
		onclick,
		children,
		...restProps
	}: ButtonProps = $props();

	// While its action runs, and while it is disabled with the focus on it, a button is held with
	// `aria-disabled`, not `disabled`, and keeps the focus (`disabledWhen`); the click is swallowed,
	// the submit of a form with it. A link without its `href` is held by its `tabindex`.
	const swallow = (event: MouseEvent) => {
		event.preventDefault();
		event.stopPropagation();
	};
</script>

{#if href}
	<a
		bind:this={ref}
		data-slot="button"
		data-inline={size === 'inline' || undefined}
		class={cn(buttonVariants({ variant, size }), className)}
		href={disabled || busy ? undefined : href}
		aria-disabled={disabled || busy}
		role={disabled || busy ? 'link' : undefined}
		tabindex={disabled ? -1 : busy ? 0 : undefined}
		onclick={disabled || busy ? swallow : (onclick as HTMLAnchorAttributes['onclick'])}
		{...restProps}
	>
		{@render children?.()}
	</a>
{:else}
	<button
		bind:this={ref}
		data-slot="button"
		data-inline={size === 'inline' || undefined}
		class={cn(buttonVariants({ variant, size }), className)}
		{type}
		{onclick}
		{...restProps}
		{@attach disabledWhen(disabled, busy)}
	>
		{@render children?.()}
	</button>
{/if}
