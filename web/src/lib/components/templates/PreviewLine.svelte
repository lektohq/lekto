<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { components } from '#lib/api/schema.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { dateBaseLabel } from '#lib/rules/describe.ts';
	import type { DateNode } from '#lib/rules/model.ts';

	// What a template gives with the document `title`: that the rule does not reach it by its date
	// (`date`), which value it lacks, or the result, which `children` draws.
	let {
		preview,
		title,
		date,
		fields,
		children
	}: {
		preview: components['schemas']['TemplatePreviewOut'];
		title: string;
		date: DateNode | null;
		fields: readonly FieldDefinition[];
		children: Snippet<[rendered: string]>;
	} = $props();
</script>

{#if preview.undated && date}
	<span class="text-muted-foreground">
		{m.template_undated({ title, base: dateBaseLabel(date, { fields }) })}
	</span>
{:else if preview.missing}
	<span class="text-muted-foreground">
		{m.template_missing({ title, value: preview.missing })}
	</span>
{:else if preview.rendered !== null && preview.rendered !== undefined}
	<span class="text-muted-foreground">{m.template_preview({ title })}</span>
	{@render children(preview.rendered)}
{/if}
