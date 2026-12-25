<script lang="ts">
	// SvelteKit says the title of a page to a screen reader as the navigation to it ends. The name
	// of one thing (a document, a rule) is loaded by then only rarely: its title is said here once
	// it stands, once per navigation.
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { afterNavigate } from '$app/navigation';

	/** The title the last navigation ended with, until another one came. */
	let early: string | null = null;
	let said = $state('');

	afterNavigate(() => {
		early = document.title;
		said = '';
	});

	$effect(() => {
		const observer = new MutationObserver(() => {
			if (early === null || document.title === early) return;
			early = null;
			said = document.title;
		});
		observer.observe(document.head, { childList: true, characterData: true, subtree: true });
		return () => observer.disconnect();
	});
</script>

<p class="sr-only" aria-live="polite" aria-atomic="true">{said}</p>
