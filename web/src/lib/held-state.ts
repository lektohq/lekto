/**
 * The history entry a navigation of the app was about to make, for a guard that holds the
 * navigation back and lets it go on later (`UnsavedGuard`, "Verwerfen"), with the state it
 * carries (the words of a search, `lib/words.ts`; U's wish to upload, `GlobalShortcuts`). The
 * state counts for that navigation only: once it arrived, failed or was held back, a later
 * navigation to the same address carries none.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
import { goto } from '$app/navigation';
import { ownState } from '#lib/entry-state.ts';

let last: { href: string; state: App.PageState } | null = null;

function absolute(url: string | URL): string {
	return new URL(url, window.location.href).href;
}

/** Go to `url` with `state` in its history entry, the signed-in user's (`entry-state.ts`), kept
 * over a reload. */
export async function gotoWithState(
	url: string | URL,
	state: App.PageState,
	options: { replace?: boolean; reset?: boolean } = {}
): Promise<void> {
	const held = { href: absolute(url), state };
	last = held;
	try {
		await goto(url, { ...options, state: ownState(state), persistState: true });
	} finally {
		if (last === held) last = null;
	}
}

/** The state the navigation to `url` under way carries, if `gotoWithState` started it. */
export function heldState(url: URL): App.PageState | undefined {
	return last && last.href === url.href ? last.state : undefined;
}
