import { describeError } from '#lib/errors.ts';
import { latest } from '#lib/latest.ts';

/**
 * The load of what a view shows, as often as it is asked for: `take` gets the answer of the
 * newest request (`latest`), `problem` says why it failed until one succeeds.
 *
 *     const list = loader(() => fetchSomething(), (found) => (items = found));
 *     $effect(() => void list.load());
 *
 * What `ask` reads before its first `await` is what an effect around `load` depends on.
 */
export function loader<T>(ask: () => Promise<T>, take: (found: T) => void) {
	const begin = latest();
	let problem = $state<string | null>(null);
	return {
		get problem() {
			return problem;
		},
		async load(): Promise<void> {
			const current = begin();
			try {
				const found = await ask();
				if (!current()) return; // overtaken
				take(found);
				problem = null;
			} catch (failure) {
				if (current()) problem = describeError(failure);
			}
		}
	};
}
