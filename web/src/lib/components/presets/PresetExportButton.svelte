<script lang="ts">
	import FileOutput from '@lucide/svelte/icons/file-output';
	import IconButton from '#lib/components/IconButton.svelte';
	import PresetExportDialog from '#lib/components/presets/PresetExportDialog.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import type { Exported } from '#lib/presets.ts';

	// "Exportieren" of a thing's editor (web/DESIGN.md, "Presets"): an icon without a word, its
	// name as tooltip, in the editor's head far from "Löschen"; it exports the saved state.
	let {
		thing,
		size = 'default'
	}: {
		thing: { kind: Exported['kind']; id: string; name: string };
		size?: 'default' | 'sm';
	} = $props();

	let open = $state(false);
</script>

<IconButton label={m.preset_export()} variant="ghost" {size} onclick={() => (open = true)}>
	<FileOutput aria-hidden="true" />
</IconButton>
<PresetExportDialog bind:open {thing} />
