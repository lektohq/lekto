<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { BASE } from '#lib/base.ts';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import { globalKeys } from '#lib/global-keys.ts';
	import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
	import { uploadDialog } from '#lib/upload-dialog.svelte.ts';

	// The shortcuts of every page (`lib/global-keys.ts`) and the dialog "Tastenkürzel", loaded
	// when first wanted. U opens the inbox's dialog "Hochladen", on the way into the inbox.
	const keydown = globalKeys({
		help: () => (shortcutsDialog.open = true),
		upload: () => {
			uploadDialog.open = true;
			if (page.url.pathname !== `${BASE}/inbox`) void goto(`${BASE}/inbox`);
		},
		go: (path) => void goto(path)
	});
</script>

<svelte:window onkeydowncapture={keydown} />

<OnDemand
	load={() => import('#lib/components/ShortcutsDialog.svelte')}
	wanted={shortcutsDialog.open}
/>
