<script lang="ts">
	import Tip from '#lib/components/Tip.svelte';
	import { FIELD_TYPE_LOOK } from '#lib/field-type-look.ts';
	import { fieldTypeLabel, type FieldType } from '#lib/fields.ts';
	import { cn } from '#lib/utils.ts';

	// A field's data type at the start of its row: the type's icon on a small tile in the type's
	// colour (web/DESIGN.md, "Master data tabs"). Its name as tooltip and for a screen reader.
	let { type, class: className }: { type: FieldType; class?: string } = $props();

	const Icon = $derived(FIELD_TYPE_LOOK[type].icon);
	const label = $derived(fieldTypeLabel(type));
</script>

<Tip text={label}>
	{#snippet children(props)}
		<span
			{...props}
			class={cn(
				'inline-grid size-8 shrink-0 place-items-center rounded-lg',
				FIELD_TYPE_LOOK[type].tone,
				className
			)}
			data-field-type={type}
		>
			<Icon class="size-4" aria-hidden="true" />
			<span class="sr-only">{label}</span>
		</span>
	{/snippet}
</Tip>
