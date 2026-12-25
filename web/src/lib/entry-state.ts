/**
 * What the app keeps in a history entry (`page.state`) belongs to the user it was kept for (`by`):
 * an entry outlives the session, and who signs in next in this tab can go back to it. The words of
 * a search, the Beam's documents, the name of a way back (a document's title, an IBAN) count for
 * that user only (web/DESIGN.md, "No plain data in addresses"). The app reads the state here and
 * nowhere else, and writes it with `ownState`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
import { page } from '$app/state';
import { session } from '#lib/session.svelte.ts';

/** The state of the history entry shown, where it is the signed-in user's; else empty. */
export function entryState(): App.PageState {
	return page.state.by === session.user?.id ? page.state : {};
}

/** `state` for a history entry, as the signed-in user's. */
export function ownState(state: App.PageState): App.PageState {
	return { ...state, by: session.user?.id };
}
