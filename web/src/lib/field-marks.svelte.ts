/**
 * Which fields of a document's form are marked on its pages: the one hovered or focused, and the
 * one jumped to, for a moment.
 */
import { onDestroy } from 'svelte';
import { marksOf, type Check } from '#lib/document-view.ts';
import { phone } from '#lib/phone.svelte.ts';

/** How long a mark jumped to stays; on a phone, where the pages take the place of the form, until
 * the next jump. */
const PINNED_MS = 2500;

export class FieldMarks {
	focused = $state<string | null>(null);
	#pinned = $state<string | null>(null);
	#unpin: ReturnType<typeof setTimeout> | undefined;
	#checkOf: (key: string) => Check | null;
	#labelOf: (key: string) => string;

	/** Created while its component is. `checkOf`: what the model said about a field, null where
	 * its quote no longer belongs to the value; `labelOf`: what the mark says. */
	constructor(checkOf: (key: string) => Check | null, labelOf: (key: string) => string) {
		this.#checkOf = checkOf;
		this.#labelOf = labelOf;
		onDestroy(() => clearTimeout(this.#unpin));
	}

	#marked = $derived.by(() =>
		[this.focused, this.#pinned === this.focused ? null : this.#pinned].flatMap((key) => {
			const check = key === null ? null : this.#checkOf(key);
			return key !== null && check ? [{ key, check }] : [];
		})
	);

	/** Their places on the pages. */
	marks = $derived.by(() =>
		this.#marked.flatMap(({ key, check }) =>
			marksOf(key, this.#labelOf(key), check, { pinned: key === this.#pinned })
		)
	);

	/** Their quotes, for the text. */
	quotes = $derived.by(() =>
		this.#marked.map(({ check }) => check.evidence?.trim() ?? '').filter((quote) => quote !== '')
	);

	/** Whether the field `key` is the one hovered, focused or jumped to. */
	active(key: string): boolean {
		return this.focused === key || this.#pinned === key;
	}

	pin(key: string): void {
		this.#pinned = key;
		clearTimeout(this.#unpin);
		if (!phone.current) this.#unpin = setTimeout(() => (this.#pinned = null), PINNED_MS);
	}
}
