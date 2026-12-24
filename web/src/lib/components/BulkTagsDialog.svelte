<script lang="ts">
	import FormDialog from '#lib/components/FormDialog.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import type { BulkAction } from '#lib/bulk.svelte.ts';
	import type { Tag } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// "Tags ändern" of the selection mode (web/DESIGN.md, "Choosing many"): the tags to add and
	// those to take away, no tag in both. The dialog holds them until they are set and is empty
	// when it opens again.
	let {
		open = $bindable(false),
		tags,
		documents,
		start
	}: {
		open?: boolean;
		tags: Tag[];
		/** The chosen documents in words: "3 Dokumente". */
		documents: string;
		start: (action: BulkAction) => Promise<void>;
	} = $props();

	let adding = $state<string[]>([]);
	let removing = $state<string[]>([]);
	$effect(() => {
		if (open) return;
		adding = [];
		removing = [];
	});
</script>

{#snippet picker(
	id: string,
	label: string,
	selected: string[],
	choose: (next: string[]) => void,
	elsewhere: string[]
)}
	<Field.Field>
		<Field.Label id="{id}-label">{label}</Field.Label>
		<TagPicker
			{id}
			{label}
			labelledby="{id}-label"
			title={m.field_tags()}
			scope="document"
			{tags}
			{selected}
			onchange={choose}
			offered={(tag) => !elsewhere.includes(tag.id)}
		/>
	</Field.Field>
{/snippet}

<FormDialog
	bind:open
	title={m.bulk_tags_title()}
	description={m.bulk_hint({ documents })}
	submitLabel={m.bulk_change()}
	disabled={adding.length === 0 && removing.length === 0}
	action={() => start({ kind: 'change_tags', add_tag_ids: adding, remove_tag_ids: removing })}
>
	{@render picker('bulk-add', m.bulk_add(), adding, (next) => (adding = next), removing)}
	{@render picker('bulk-remove', m.bulk_remove(), removing, (next) => (removing = next), adding)}
</FormDialog>
