<script lang="ts">
	// `DateInput` in component tests: a plain date input stands in (with a time for
	// `granularity` `minute`), with the same props (`tests/setup.ts`).
	//
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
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
	}: {
		value?: string;
		id?: string;
		label: string;
		min?: string;
		max?: string;
		granularity?: 'day' | 'minute';
		disabled?: boolean;
		invalid?: boolean;
		/** The id of what says more about it: the error below it. */
		describedby?: string;
		class?: string;
		onchange?: (value: string) => void;
	} = $props();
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
