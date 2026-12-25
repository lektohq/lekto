<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { mergeProps } from 'bits-ui';
	import TipGroup from '#lib/components/TipGroup.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import TipOption from '#lib/components/TipOption.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { COLOR_LABELS } from '#lib/color-labels.ts';
	import { hexOf, isHex, isPalette, PALETTE, type PaletteColor } from '#lib/colors.ts';
	import { m } from '#lib/paraglide/messages.js';

	// A colour of the palette, an own one or none: twelve swatches, and behind "More colours" the
	// browser's colour picker with a field for `#rrggbb`. Opening these changes nothing, only what
	// is picked or typed there does. A text that is no colour leaves the one before: the field
	// says so, and `onunreadable` tells the caller as long as the text stands there.
	let {
		value = $bindable(null),
		id,
		onunreadable
	}: {
		value?: string | null;
		id: string;
		onunreadable?: (unreadable: boolean) => void;
	} = $props();

	/** Where the browser's picker starts, and what a colour in the field looks like. */
	const EXAMPLE = '#b45309';

	let more = $state(false);
	const own = $derived(isHex(value) ? value : null);
	// What was typed into the field, and the colour with it: it stands there as typed until
	// another colour is chosen elsewhere (a swatch, the browser's picker, the dialog's next item).
	let typed = $state<{ text: string; value: string | null } | null>(null);
	const text = $derived(typed && typed.value === value ? typed.text : null);
	const unreadable = $derived(text !== null && hexOf(text) === null);

	$effect(() => {
		onunreadable?.(unreadable);
		return () => onunreadable?.(false);
	});

	function type(next: string) {
		value = hexOf(next) ?? value;
		typed = { text: next, value };
	}

	function pick(next: string) {
		value = next.toLowerCase();
		typed = null;
	}

	// The swatches as a radio group: the arrows move the choice, Tab leaves the group. On a phone
	// each takes a tap within 44 pixels (36 and 4 beyond the border, the gaps 8: none overlap).
	const CHOICES: readonly (PaletteColor | null)[] = [null, ...PALETTE];
	const focused = $derived<PaletteColor | null>(isPalette(value) ? value : null);

	function choose(color: PaletteColor | null) {
		value = color;
		typed = null;
		more = false;
	}

	function arrows(event: KeyboardEvent & { currentTarget: HTMLElement }) {
		const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
		if (!step) return;
		event.preventDefault();
		const next = CHOICES[(CHOICES.indexOf(focused) + step + CHOICES.length) % CHOICES.length];
		choose(next);
		const radios = event.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]');
		radios[CHOICES.indexOf(next)]?.focus();
	}
</script>

<div class="flex flex-col gap-3">
	<div
		role="radiogroup"
		aria-labelledby="{id}-label"
		class="flex flex-wrap gap-1.5 max-sm:gap-2"
		tabindex="-1"
		onkeydown={arrows}
	>
		<TipGroup>
			<TipOption text={m.color_none()}>
				{#snippet children(props)}
					<button
						{...mergeProps(props, { onclick: () => choose(null) })}
						type="button"
						role="radio"
						aria-checked={value === null}
						tabindex={focused === null ? 0 : -1}
						aria-label={m.color_none()}
						class="relative grid size-8 place-items-center rounded-full border border-dashed bg-background aria-checked:ring-2 aria-checked:ring-ring aria-checked:ring-offset-2 aria-checked:ring-offset-background max-sm:hit-area max-sm:size-9"
					>
						{#if value === null}<Check
								class="size-4 text-muted-foreground"
								aria-hidden="true"
							/>{/if}
					</button>
				{/snippet}
			</TipOption>
			{#each PALETTE as color (color)}
				<TipOption text={COLOR_LABELS[color]()}>
					{#snippet children(props)}
						<button
							{...mergeProps(props, { onclick: () => choose(color) })}
							type="button"
							role="radio"
							aria-checked={value === color}
							tabindex={focused === color ? 0 : -1}
							aria-label={COLOR_LABELS[color]()}
							class="relative grid size-8 place-items-center rounded-full border border-(--chip-fg)/30 bg-(--chip-bg) text-(--chip-fg) aria-checked:ring-2 aria-checked:ring-ring aria-checked:ring-offset-2 aria-checked:ring-offset-background max-sm:hit-area max-sm:size-9"
							style="--chip-bg: var(--tag-{color}); --chip-fg: var(--tag-{color}-foreground)"
						>
							{#if value === color}<Check class="size-4" aria-hidden="true" />{/if}
						</button>
					{/snippet}
				</TipOption>
			{/each}
		</TipGroup>
	</div>
	{#if more || own}
		<Card.Root size="sm" class="flex flex-wrap items-center gap-2">
			<input
				type="color"
				value={own ?? EXAMPLE}
				oninput={(event) => pick(event.currentTarget.value)}
				aria-label={m.color_own_pick()}
				class="h-11 w-11 cursor-pointer rounded-lg border bg-card p-0.5"
			/>
			<Input
				id="{id}-hex"
				value={text ?? own ?? ''}
				oninput={(event) => type(event.currentTarget.value)}
				placeholder={EXAMPLE}
				maxlength={7}
				spellcheck={false}
				aria-label={m.color_own_hex()}
				aria-invalid={unreadable || undefined}
				aria-describedby={unreadable ? `${id}-hex-error` : undefined}
				class="w-28 font-mono"
			/>
			<InfoHint text={m.color_own_hint()} about={m.color_own_hex()} />
			{#if unreadable}
				<Field.Error id="{id}-hex-error" class="basis-full">
					{m.color_own_invalid({ example: EXAMPLE })}
				</Field.Error>
			{/if}
		</Card.Root>
	{:else}
		<div>
			<Button variant="ghost" size="sm" onclick={() => (more = true)}>
				{m.color_more()}
			</Button>
		</div>
	{/if}
</div>
