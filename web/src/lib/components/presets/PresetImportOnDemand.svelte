<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import type { ComponentProps } from 'svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import type PresetImportDialogPart from './PresetImportDialog.svelte';

	// The import of a preset, loaded when it first opens: the editors of the master data and of
	// YAML come with it. It stays once loaded, also while it closes.
	let { open = $bindable(false), ...rest }: ComponentProps<typeof PresetImportDialogPart> =
		$props();
</script>

<OnDemand
	load={() => import('./PresetImportDialog.svelte')}
	wanted={open}
	ahead={false}
	onfail={() => (open = false)}
>
	{#snippet children(PresetImportDialog)}
		<PresetImportDialog bind:open {...rest} />
	{/snippet}
</OnDemand>
