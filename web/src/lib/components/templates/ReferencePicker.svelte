<script lang="ts" module>
	export interface Reference {
		id: string;
		title: string;
		/** Tells documents apart whose titles a pattern made alike ("2026/04"). */
		filename: string;
	}
</script>

<script lang="ts">
	import ChevronsUpDown from '@lucide/svelte/icons/chevrons-up-down';
	import { untrack } from 'svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import PickerShell from '#lib/components/PickerShell.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Command from '#lib/components/ui/command/index.ts';
	import { searchTyped } from '#lib/document-search.ts';
	import { loader } from '#lib/loader.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { newestReferences } from '#lib/templates/preview.ts';

	// The document a template is shown with. At first the newest of the type (a title pattern's)
	// or of the types (a template field's), else the newest the user may read; typing searches
	// the words of all documents (without a search index: the titles of the newest).
	let {
		value = $bindable(null),
		documentType,
		documentTypes = null,
		preselect = true,
		label,
		id,
		exclude
	}: {
		value?: Reference | null;
		documentType?: string | null;
		/** The types to choose from first, in place of `documentType` (a template field's). */
		documentTypes?: readonly string[] | null;
		/** Whether the newest document is chosen at first (a template's example); without, the
		 * newest are only fetched once the list opens. */
		preselect?: boolean;
		/** What the trigger says (and is named) while nothing is chosen. */
		label?: string;
		/** The id of the trigger, for who gives it the focus. */
		id?: string;
		/** A document not to offer (the one being related). */
		exclude?: string;
	} = $props();

	let open = $state(false);
	let query = $state('');
	/** The newest documents; null until they are read. */
	let recent = $state<Reference[] | null>(null);
	let found = $state<Reference[] | null>(null);

	const short = (item: { id: string; title: string; original_filename: string }): Reference => ({
		id: item.id,
		title: item.title,
		filename: item.original_filename
	});

	const newest = loader(
		() => newestReferences(documentTypes, documentType),
		(documents) => {
			recent = documents.map(short);
			if (preselect && value === null) value = recent[0] ?? null;
		}
	);
	$effect(() => {
		if (preselect || open) void newest.load();
	});

	$effect(() =>
		searchTyped(query, {
			recent: () => untrack(() => recent),
			read: short,
			show: (documents) => (found = documents)
		})
	);

	const listed = $derived(found ?? recent);
	const shown = $derived((listed ?? []).filter((item) => item.id !== exclude));

	function choose(item: Reference) {
		value = item;
		open = false;
		query = '';
	}
</script>

<PickerShell
	bind:open
	title={label ?? m.template_reference_choose()}
	class="w-(--bits-popover-anchor-width) min-w-64"
>
	{#snippet trigger(props)}
		<Button
			{...props}
			{...id ? { id } : {}}
			variant="outline"
			class="w-full justify-between font-normal"
			aria-label={value ? m.template_reference_choose() : (label ?? m.template_reference_choose())}
		>
			<span class="truncate">{value?.title ?? label ?? m.template_reference_none()}</span>
			<ChevronsUpDown class="opacity-50" aria-hidden="true" />
		</Button>
	{/snippet}
	<Command.Root shouldFilter={false}>
		<Command.Input
			bind:value={query}
			placeholder={m.template_reference_search()}
			aria-label={m.template_reference_search()}
		/>
		{#if listed === null || (newest.problem && !found)}
			<div class="p-2">
				<PanelState problem={newest.problem} loading={listed === null} onretry={newest.load} />
			</div>
		{/if}
		{#if listed}
			<Command.List aria-label={label ?? m.template_reference_choose()}>
				<Command.Empty class="py-4 text-center text-sm text-muted-foreground">
					{m.template_reference_empty()}
				</Command.Empty>
				{#each shown as item (item.id)}
					<Command.Item
						value={item.id}
						onSelect={() => choose(item)}
						class="flex-col items-start gap-0"
					>
						<span class="max-w-full truncate">{item.title}</span>
						<span class="max-w-full truncate text-xs text-muted-foreground">{item.filename}</span>
					</Command.Item>
				{/each}
			</Command.List>
		{/if}
	</Command.Root>
</PickerShell>
