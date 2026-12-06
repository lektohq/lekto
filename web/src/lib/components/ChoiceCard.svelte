<script lang="ts" generics="T">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-fields.md`.
	import type { Snippet } from 'svelte';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import { cn } from '#lib/utils.ts';

	// One answer of a choice among a few, as a card (web/DESIGN.md, "Checkboxes, radios,
	// switches"): the radio at the start, what the answer is and does beside it. Chosen, the card
	// takes `border-primary` and `bg-panel`, a border, no ring. With `group` it takes part in a
	// group bound by value; alone `checked` and `onchange` say and change it. The card is the label:
	// a click anywhere chooses it. While its radio cannot be chosen (`disabled`, or a disabled
	// fieldset around it) the card greys whole, once and at half; the radio does not grey again
	// (web/DESIGN.md, "Components"). Its pointer and its hover follow the radio too: a card that
	// cannot be chosen shows neither a hand nor a hover, whichever says so.
	let {
		name,
		value,
		group = $bindable(),
		checked,
		onchange,
		disabled = false,
		class: className,
		children
	}: {
		name: string;
		value?: T;
		group?: T;
		checked?: boolean;
		onchange?: () => void;
		disabled?: boolean;
		class?: string;
		children: Snippet;
	} = $props();
</script>

<label
	class={cn(
		'flex cursor-pointer items-start gap-3 rounded-xl border bg-card p-3 transition-colors has-[>input:checked]:border-primary has-[>input:checked]:bg-panel has-[>input:disabled]:cursor-not-allowed has-[>input:disabled]:opacity-50 has-[>input:enabled:not(:checked)]:hover:bg-secondary/60',
		className
	)}
>
	<ChoiceBox
		type="radio"
		{name}
		{value}
		bind:group
		{checked}
		{disabled}
		{onchange}
		class="mt-0.5 disabled:opacity-100"
	/>
	<span class="flex min-w-0 flex-1 flex-col gap-0.5">{@render children()}</span>
</label>
