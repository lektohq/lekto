<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { onNavigate } from '$app/navigation';
	import { setAppBadge } from '#lib/app-badge.ts';
	import { retryDelay } from '#lib/backoff.ts';
	import AppShell from '#lib/components/AppShell.svelte';
	import GlobalShortcuts from '#lib/components/GlobalShortcuts.svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { events } from '#lib/events.svelte.ts';
	import { inbox } from '#lib/inbox.svelte.ts';
	import { closeWaiting, settleSubscription } from '#lib/push-device.ts';
	import { recheckSession, session } from '#lib/session.svelte.ts';
	import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
	import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
	import { unsaved } from '#lib/unsaved.svelte.ts';
	import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
	import { uploads } from '#lib/upload.svelte.ts';
	import { whileVisible } from '#lib/visible.ts';

	let { children } = $props();

	// The effects below follow the signed-in user's id, not the user object.
	const userId = $derived(session.user?.id ?? null);

	// The installed app's icon shows the caller's own inbox, also while the counter counts
	// everyone's (web/DESIGN.md, "App"), as soon as it is read; until then it stays as a
	// notification set it. With nothing waiting, the notification that said so closes.
	$effect(() => {
		if (!userId || inbox.own === null) return;
		setAppBadge(inbox.own);
		if (inbox.own === 0) void closeWaiting();
	});

	// A push subscription this browser still has from someone else (their session ran out, they
	// never signed out) ends when another user starts the app; their own stays, also under
	// another address.
	$effect(() => {
		if (userId) void settleSubscription(userId);
	});

	// After a reconnect the session is asked for anew and the counter read again.
	$effect(() => {
		const reconnected = events.generation > 0;
		// At the start `inbox.start()` reads the counter itself.
		if (!userId || !reconnected) return;
		void recheckSession();
		void inbox.refresh();
	});

	// Back in front, the session is asked for anew; also where the browser brings the page back
	// as it was left (its back button, from a page elsewhere).
	$effect(() => {
		if (!userId) return;
		// Who sees the page again has not left it: what is unsaved asks as before.
		const again = () => {
			unsaved.arrived();
			void recheckSession();
		};
		const seen = () => {
			if (document.visibilityState === 'visible') again();
		};
		const back = (event: PageTransitionEvent) => {
			if (event.persisted) again();
		};
		document.addEventListener('visibilitychange', seen);
		window.addEventListener('pageshow', back);
		return () => {
			document.removeEventListener('visibilitychange', seen);
			window.removeEventListener('pageshow', back);
		};
	});

	// What stands over the page without being part of it goes with the page, however it is left
	// (the forward button, a jump in the history); a form does so itself (`UnsavedGuard`).
	onNavigate(({ from, to }) => {
		if (from?.url.pathname === to?.url.pathname) return;
		shortcutsDialog.open = false;
		uploadDialog.open = false;
		skippedDialog.close();
	});

	// Attempts in a row that the API closed; the wait before the next one grows with them.
	let failures = 0;
	$effect(() => {
		if (events.connected) failures = 0;
	});

	// One event stream while someone is signed in; it closes with the session (sign-out, 401).
	// A tab that is hidden for a while lets go of it and opens it again when it is shown, as a
	// reconnect (the pages read anew; `lib/visible.ts`).
	$effect(() => {
		if (!userId) return;
		let retry: ReturnType<typeof setTimeout> | undefined;
		let ended = false;
		let paused = false;
		failures = 0;
		const open = () => {
			paused = false;
			events.start(async () => {
				if (ended) return;
				// Without a session it leads to the sign-in page, as another user it starts
				// afresh; while the API is not reachable the user stays and the stream tries again.
				await recheckSession();
				if (!ended && !paused && session.user) retry = setTimeout(open, retryDelay(++failures));
			});
		};
		const unwatch = whileVisible(open, () => {
			paused = true;
			clearTimeout(retry);
			events.pause();
		});
		inbox.start();
		return () => {
			ended = true;
			unwatch();
			clearTimeout(retry);
			inbox.stop();
			events.stop();
			uploads.reset();
		};
	});
</script>

<AppShell>
	{@render children()}
</AppShell>
<!-- The dialogs of the master data open from any page, loaded once one is asked for
     (`OnDemand`). -->
{#if userId}
	<GlobalShortcuts />
	<OnDemand
		load={() => import('#lib/components/MasterDataDialogHost.svelte')}
		wanted={masterDataDialogs.request !== null || masterDataDialogs.nested.length > 0}
		onfail={() => masterDataDialogs.closeAll()}
	/>
	<OnDemand
		load={() => import('#lib/components/BulkSkipped.svelte')}
		wanted={skippedDialog.shown !== null}
		onfail={() => skippedDialog.close()}
	/>
{/if}
