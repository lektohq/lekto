/**
 * "Details" of an action on many documents or of a rule's application: the documents it left as
 * they were. One dialog in the app's layout shows them (`BulkSkipped`), so that the button of a
 * toast acts also once the page the action began on is left.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
 */
import type { components } from '#lib/api/schema.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';

export type Skipped = components['schemas']['SkippedOut'];

/** What the page names the documents of its action by. */
export interface Names {
	/** The titles by id, as the page showed them; the dialog asks for the others. */
	titles: Readonly<Record<string, string>>;
	/** Names the fields a reason speaks of. */
	lookup: Lookup | null;
}

class SkippedDialog {
	/** What is shown; null while the dialog is closed. */
	shown = $state.raw<({ skipped: readonly Skipped[] } & Names) | null>(null);

	show(skipped: readonly Skipped[], names: Names): void {
		this.shown = { skipped, ...names };
	}

	close(): void {
		this.shown = null;
	}
}

export const skippedDialog = new SkippedDialog();
