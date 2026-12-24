<script lang="ts">
	// `DateInput` in component tests: a plain date input stands in (with a time for
	// `granularity` `minute`), with the same props (`tests/setup.ts`).
	//
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
	import type { ComponentProps } from 'svelte';
	import type DateInput from '#lib/components/DateInput.svelte';

	let {
		value = $bindable(''),
		id,
		label,
		min,
		max,
		granularity = 'day',
		disabled = false,
		invalid = false,
		describedby,
		class: className,
		onchange
	}: ComponentProps<typeof DateInput> = $props();
</script>

<input
	data-stand="DateInput"
	{id}
	class={className}
	type={granularity === 'minute' ? 'datetime-local' : 'date'}
	aria-label={label}
	aria-invalid={invalid || undefined}
	aria-describedby={describedby}
	{min}
	{max}
	{disabled}
	bind:value
	oninput={(event) => onchange?.(event.currentTarget.value)}
/>
