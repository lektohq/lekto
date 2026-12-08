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
	// when first wanted. U goes into the inbox and opens its dialog "Hochladen" once there: a page
	// that keeps the user (unsaved changes) leaves nothing open for later.
	const INBOX = `${BASE}/inbox`;
	const keydown = globalKeys({
		help: () => (shortcutsDialog.open = true),
		upload: () => {
			if (page.url.pathname === INBOX) uploadDialog.open = true;
			else
				void goto(INBOX).then(() => {
					if (page.url.pathname === INBOX) uploadDialog.open = true;
				});
		},
		go: (path) => void goto(path)
	});
</script>

<svelte:window onkeydowncapture={keydown} />

<OnDemand
	load={() => import('#lib/components/ShortcutsDialog.svelte')}
	wanted={shortcutsDialog.open}
/>
