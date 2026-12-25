/**
 * The way back after a jump (web/DESIGN.md, "Navigation between list and detail"): a place that
 * sends a person to a document (the Beam, a dialog) puts its name into the new history entry
 * (`page.state.from`); the document's `BackLink` names it and goes back in the history, to the
 * place as it was, with its dialog open. The Beam's jump takes the Beam's own entry, so that way
 * leads to the place without it. Over several jumps it goes back one step at a time, as the back
 * button does.
 */
import { entryState } from '#lib/entry-state.ts';
import { gotoWithState } from '#lib/held-state.ts';
import { returnTo } from '#lib/return-to.svelte.ts';

/** Go to `href`, so that its way back leads here, named `label`; with `replace`, in place of the
 * current history entry (what the jump leaves, the Beam). */
export function jumpTo(href: string, label: string, replace = false): Promise<void> {
	return gotoWithState(href, { from: { label } }, { replace });
}

/** Leave a document (it was deleted or handed over): back where a jump came from, else to the
 * inbox or the document list as it was left. */
export async function leaveDocument(inbox: boolean): Promise<void> {
	if (entryState().from) history.back();
	else await (inbox ? returnTo.goInbox() : returnTo.goDocuments());
}
