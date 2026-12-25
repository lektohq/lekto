<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { PAGES } from '#lib/addresses.ts';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import { globalKeys } from '#lib/global-keys.ts';
	import { gotoWithState } from '#lib/held-state.ts';
	import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
	import { uploadDialog } from '#lib/upload-dialog.svelte.ts';

	// The shortcuts of every page (`lib/global-keys.ts`) and the dialog "Tastenkürzel", loaded
	// when first wanted. U opens the inbox's dialog "Hochladen": in the inbox at once, from another
	// page with the wish in the history entry of the inbox, which opens it there. A page that keeps
	// the user (unsaved changes) passes the wish on with "Verwerfen" (`lib/held-state.ts`); where
	// the user stays, nothing opens later.
	const INBOX = PAGES.inbox;
	const keydown = globalKeys({
		help: () => (shortcutsDialog.open = true),
		upload: () => {
			if (page.url.pathname === INBOX) uploadDialog.open = true;
			else void gotoWithState(INBOX, { upload: true });
		},
		go: (path) => void goto(path)
	});
</script>

<svelte:window onkeydowncapture={keydown} />

<OnDemand
	load={() => import('#lib/components/ShortcutsDialog.svelte')}
	wanted={shortcutsDialog.open}
	onfail={() => (shortcutsDialog.open = false)}
/>
