/**
 * What the references in an address name, asked of the API once and kept for the page: the
 * values of facts (`fact-refs`) and the conditions of the filters (`filter-conditions`). A
 * refusal (403, 404, 422) stays; after a failure that passes (no answer, 5xx) the reference is
 * asked again, by whoever reads it after a wait (`retryDelay`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { retryDelay } from '#lib/backoff.ts';
import { isPassing } from '#lib/errors.ts';

export function refCache<V>(fetch: (ref: string) => Promise<V>) {
	// What each reference names; null where the API refused to tell.
	const values = new SvelteMap<string, V | null>();
	// Asked once, answered, refused or still on its way; not reactive.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const asked = new Set<string>();
	// Waiting out a failure that passes: once one leaves it, its readers ask again.
	const waiting = new SvelteSet<string>();
	// How often each failed in a row, and the timers that end the waits; not reactive.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const failures = new Map<string, number>();
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const timers = new Set<ReturnType<typeof setTimeout>>();
	// Counts the times all of it was forgotten: an answer that comes after one is dropped.
	let epoch = 0;

	function remember(ref: string, value: V): void {
		values.set(ref, value);
		failures.delete(ref);
	}

	async function ask(ref: string): Promise<void> {
		const forgotten = epoch;
		try {
			const value = await fetch(ref);
			if (forgotten === epoch) remember(ref, value);
		} catch (error) {
			if (forgotten !== epoch) return;
			if (!isPassing(error)) {
				// Unless learned from another answer meanwhile.
				if (!values.has(ref)) values.set(ref, null);
				return;
			}
			const count = (failures.get(ref) ?? 0) + 1;
			failures.set(ref, count);
			waiting.add(ref);
			asked.delete(ref);
			const timer = setTimeout(() => {
				timers.delete(timer);
				waiting.delete(ref);
			}, retryDelay(count));
			timers.add(timer);
		}
	}

	return {
		/** What `ref` names: undefined while the API has not told it (then it asks), null
		 * where it refused. */
		of(ref: string): V | null | undefined {
			const found = values.get(ref);
			// `waiting` first: a reader has to see it end.
			if (found === undefined && !waiting.has(ref) && !asked.has(ref)) {
				asked.add(ref);
				void ask(ref);
			}
			return found;
		},

		/** Remembers what `answer` brings, as `entries` reads it, unless all was forgotten while
		 * it was on its way; passes the answer on. */
		async learn<T>(answer: Promise<T>, entries: (found: T) => [string, V][]): Promise<T> {
			const forgotten = epoch;
			const found = await answer;
			if (forgotten === epoch) for (const [ref, value] of entries(found)) remember(ref, value);
			return found;
		},

		/** Forget every value and what was asked. */
		forget(): void {
			epoch += 1;
			values.clear();
			asked.clear();
			waiting.clear();
			failures.clear();
			for (const timer of timers) clearTimeout(timer);
			timers.clear();
		}
	};
}
