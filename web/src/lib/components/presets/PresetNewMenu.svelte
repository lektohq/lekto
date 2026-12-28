<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Plus from '@lucide/svelte/icons/plus';
	import { goto } from '$app/navigation';
	import type { PresetWay } from '#lib/components/presets/PresetImportDialog.svelte';
	import PresetImportDialog from '#lib/components/presets/PresetImportOnDemand.svelte';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import type { PresetImport, PresetKind } from '#lib/presets.ts';
	import { cn } from '#lib/utils.ts';

	// "Neue Regel", "Neuer Webhook" where they are made (web/DESIGN.md, "Presets"): a menu that
	// makes an empty one (`href`) or opens the import of its kind, from `lektohq/lekto-presets`
	// or pasted.
	let {
		label,
		href,
		kind,
		title,
		onimported
	}: {
		/** "Neue Regel". */
		label: string;
		/** Where an empty one is made. */
		href: string;
		kind: PresetKind;
		/** The import dialog's title: "Regeln importieren". */
		title: string;
		onimported?: (result: PresetImport) => void;
	} = $props();

	let open = $state(false);
	let way = $state<PresetWay>('catalog');

	function start(next: PresetWay) {
		way = next;
		open = true;
	}
</script>

<DropdownMenu.Root>
	<DropdownMenu.Trigger class={cn(buttonVariants())}>
		<Plus aria-hidden="true" />
		{label}
		<ChevronDown aria-hidden="true" />
	</DropdownMenu.Trigger>
	<DropdownMenu.Content align="end" class="w-64">
		<DropdownMenu.Item onSelect={() => void goto(href)}>{m.preset_new_empty()}</DropdownMenu.Item>
		<DropdownMenu.Item onSelect={() => start('catalog')}>
			{m.preset_new_catalog()}
		</DropdownMenu.Item>
		<DropdownMenu.Item onSelect={() => start('paste')}>{m.preset_new_paste()}</DropdownMenu.Item>
	</DropdownMenu.Content>
</DropdownMenu.Root>
<PresetImportDialog bind:open {title} {way} kinds={[kind]} {onimported} />
