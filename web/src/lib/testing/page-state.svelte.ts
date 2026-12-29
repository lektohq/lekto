/**
 * A stand-in for SvelteKit's `page` from `$app/state` that pages react to, for tests that move
 * from one address to another: `vi.mock('$app/state', () => import('#lib/testing/app-state.ts'))`,
 * then `goTo(…)`.
 */
export const testPage = $state<{
	url: URL;
	params: Record<string, string>;
	state: App.PageState;
}>({
	// Replaced as a whole, never changed in place (as SvelteKit's).
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	url: new URL('http://lekto/ui/inbox'),
	params: {},
	state: {}
});

// The history entries a test went through, the current one last.
let entries: { url: URL; state: App.PageState }[] = [{ url: testPage.url, state: {} }];

/** Go to `href` (below `http://lekto`) with these route parameters and this history entry. */
export function goTo(
	href: string,
	params: Record<string, string> = {},
	state: App.PageState = {}
): void {
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	testPage.url = new URL(href, 'http://lekto');
	testPage.params = params;
	testPage.state = state;
	entries = [{ url: testPage.url, state }];
}

// The navigation under way, the newest one.
let newest = 0;

/** A stand-in for `goto` of `$app/navigation` that keeps the history entries:
 * `vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'))`, with
 * `history.go` spied on by `fakeBack`. As with SvelteKit's router, a navigation takes a while,
 * and a newer one, also one that only changes the entry (`shallow`), ends it unfinished. */
export async function fakeGoto(
	url: string | URL,
	options: { state?: App.PageState; replace?: boolean; shallow?: boolean } = {}
): Promise<void> {
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const to = new URL(String(url), testPage.url);
	await Promise.resolve(); // finds the route
	const mine = ++newest;
	if (!options.shallow) await Promise.resolve(); // loads the page
	if (mine !== newest) return;
	testPage.url = to;
	testPage.state = options.state ?? {};
	if (options.replace) entries.pop();
	entries.push({ url: testPage.url, state: testPage.state });
}

/** A stand-in for a step back in the history: the entry before. */
export function fakeBack(): void {
	if (entries.length > 1) entries.pop();
	[testPage.url, testPage.state] = [
		entries[entries.length - 1].url,
		entries[entries.length - 1].state
	];
}
