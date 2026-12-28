<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import '../app.css';
	import { ModeWatcher, mode } from 'mode-watcher';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { answerOpen } from '#lib/app-open.ts';
	import { startAppUpdates } from '#lib/app-update.ts';
	import LateTitle from '#lib/components/LateTitle.svelte';
	import { Toaster } from '#lib/components/ui/sonner/index.ts';
	import { BASE } from '#lib/base.ts';
	import { entryState } from '#lib/entry-state.ts';
	import { keepFocus } from '#lib/focus-keeper.ts';
	import { getLocale } from '#lib/i18n.ts';
	// Listens from the start for the browser's offer to install.
	import '#lib/install.svelte.ts';
	import { entryShown } from '#lib/open-layers.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { tendShares } from '#lib/shared-files.ts';
	import { setThemeColor } from '#lib/theme-color.ts';

	let { children } = $props();

	$effect(() => {
		document.documentElement.lang = getLocale();
	});

	$effect(() => {
		setThemeColor(mode.current === 'dark');
	});

	// Each page, and each state of its history entry, that the app shows: what the browser's back
	// button closes (`lib/open-layers.svelte.ts`) counts from there.
	$effect(() => {
		void page.url;
		void entryState();
		entryShown();
	});

	// What was shared with the app stays on the device for an hour and for one person: looked
	// after at the start, when someone signs in and whenever the app comes to the front.
	const user = $derived(session.user?.id ?? null);
	$effect(() => {
		const tend = () => {
			if (document.visibilityState === 'visible') void tendShares({ user }).catch(() => undefined);
		};
		tend();
		document.addEventListener('visibilitychange', tend);
		return () => document.removeEventListener('visibilitychange', tend);
	});

	onMount(() => {
		startAppUpdates();
		// What has the focus may leave the page; the focus stays.
		const letGo = keepFocus();
		// A tap on a notification moves the open app through its router.
		const unanswered = answerOpen(BASE, (path) => goto(path));
		return () => {
			letGo();
			unanswered();
		};
	});
</script>

<!-- No transition-blocking <style> element. -->
<ModeWatcher disableHeadScriptInjection disableTransitions={false} />
{@render children()}
<LateTitle />
<!-- After the page: Tab reaches the page first. -->
<!-- At the top in the middle, just below the header (its 64 px and its line; web/DESIGN.md,
     "Alerts"). Beside the notch and above the home indicator of the installed app ("App"): the
     library takes `mobileOffset` up to 600 px of width only, `offset` wider (a phone held
     sideways). -->
<Toaster
	position="top-center"
	richColors={false}
	closeButton
	offset={{
		top: 'calc(65px + 12px + env(safe-area-inset-top))',
		right: 'calc(24px + env(safe-area-inset-right))',
		bottom: 'calc(24px + env(safe-area-inset-bottom))',
		left: 'calc(24px + env(safe-area-inset-left))'
	}}
	mobileOffset={{
		top: 'calc(65px + 8px + env(safe-area-inset-top))',
		right: 'calc(16px + env(safe-area-inset-right))',
		bottom: 'calc(16px + env(safe-area-inset-bottom))',
		left: 'calc(16px + env(safe-area-inset-left))'
	}}
/>
