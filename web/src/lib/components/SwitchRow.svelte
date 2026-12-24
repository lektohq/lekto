<script lang="ts">
	import InfoHint from '#lib/components/InfoHint.svelte';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import { cn } from '#lib/utils.ts';

	// A setting that stays, as a row (web/DESIGN.md, "Fields"): the label with its `InfoHint`,
	// under it one short line that says what the switch does (none where the label says it), the `Switch` at the end. In a dialog
	// or form it takes effect with its save, elsewhere at once.
	let {
		checked = $bindable(false),
		label,
		line,
		hint,
		disabled = false,
		class: className
	}: {
		checked?: boolean;
		label: string;
		/** What the switch does, one short line. */
		line?: string;
		/** What explains it, behind the info button beside the label. */
		hint?: string;
		disabled?: boolean;
		class?: string;
	} = $props();

	const uid = $props.id();
</script>

<div class={cn('flex items-center gap-3', className)}>
	<div class="flex min-w-0 flex-1 flex-col gap-0.5">
		<div class="flex items-center gap-1">
			<span id="{uid}-label" class="text-sm font-medium">{label}</span>
			{#if hint}<InfoHint text={hint} about={label} id="{uid}-hint" />{/if}
		</div>
		{#if line}<p id="{uid}-line" class="text-sm text-muted-foreground">{line}</p>{/if}
	</div>
	<Switch
		bind:checked
		{disabled}
		aria-labelledby="{uid}-label"
		aria-describedby={cn(line && `${uid}-line`, hint && `${uid}-hint`) || undefined}
	/>
</div>
