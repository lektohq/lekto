<script lang="ts" generics="Part extends Component<never>">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import { onMount, untrack, type Component, type Snippet } from 'svelte';
	import { loadPart } from '#lib/app-part.ts';
	import Loading from '#lib/components/Loading.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { describeError, reportError } from '#lib/errors.ts';

	// A part of the app whose code is loaded when it is first wanted, not with every page before
	// its first picture (the Beam, the dialogs of the master data, a tab with charts). Once the page
	// stands and the browser is idle it is loaded ahead. Until it is there "Lädt …" stands in its
	// place. Where the code does not arrive the page stays as it is: the problem stands in the
	// part's place, with the way to try again, or, for what opens over the page (`onfail`), in a
	// toast.
	let {
		load,
		wanted,
		ahead = true,
		onfail,
		children
	}: {
		/** The import of the part (`() => import('…svelte')`). */
		load: () => Promise<{ default: Part }>;
		/** Something asks for the part now. */
		wanted: boolean;
		/** Load it before it is wanted. */
		ahead?: boolean;
		/** What asked for the part takes that back, so that asking again loads it again. */
		onfail?: () => void;
		/** How the part is drawn, where it takes something; without, it takes nothing. */
		children?: Snippet<[Part]>;
	} = $props();

	/** How long the page may stand before the part is loaded ahead without an idle moment. */
	const AHEAD_MS = 3000;

	let Loaded = $state.raw<Part | null>(null);
	/** Why it did not arrive; it stays until the part does. */
	let problem = $state<string | null>(null);
	let pending: Promise<void> | null = null;

	function fetch() {
		pending ??= loadPart(load).then(
			(module) => {
				Loaded = module.default;
			},
			(error: unknown) => {
				pending = null;
				if (!wanted) return;
				if (!onfail) problem = describeError(error);
				else {
					reportError(error);
					onfail();
				}
			}
		);
	}

	$effect(() => {
		if (wanted && !Loaded) untrack(fetch);
	});

	onMount(() => {
		if (!ahead) return;
		if ('requestIdleCallback' in window) {
			const idle = window.requestIdleCallback(fetch, { timeout: AHEAD_MS });
			return () => window.cancelIdleCallback(idle);
		}
		const timer = setTimeout(fetch, AHEAD_MS);
		return () => clearTimeout(timer);
	});
</script>

{#if Loaded}
	{#if children}
		{@render children(Loaded)}
	{:else}
		{const Bare = $derived(Loaded as unknown as Component)}
		<Bare />
	{/if}
{:else if problem}
	<LoadProblem {problem} onretry={fetch} />
{:else if wanted && !onfail}
	<Loading />
{/if}
