/** How long a field waits after a key before it asks. */
export const TYPING_PAUSE_MS = 250;
/** How long a burst of events or changes may pause before what follows from it runs. */
export const BURST_PAUSE_MS = 300;
/** The same for what is dear to read or changes many rows: a whole list, the conditions of a
 * filter. */
export const LIST_PAUSE_MS = 400;

/** The longest a call waits while others go on: events come for minutes (an import). */
const LONGEST_WAIT_MS = 3000;

/**
 * `coalesced(run)` runs `run` once, `wait` ms after the last of a burst of calls, instead of
 * once for each; where the burst goes on, every `LONGEST_WAIT_MS`. `wait` may be a function,
 * asked at each call. `flush()` runs a call still waiting at once, `cancel()` drops it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
export function coalesced(
	run: () => void,
	wait: number | (() => number) = BURST_PAUSE_MS
): { (): void; cancel(): void; flush(): void } {
	let pause: ReturnType<typeof setTimeout> | undefined;
	let longest: ReturnType<typeof setTimeout> | undefined;
	const call = () => {
		clearTimeout(pause);
		pause = setTimeout(call.flush, typeof wait === 'function' ? wait() : wait);
		longest ??= setTimeout(call.flush, LONGEST_WAIT_MS);
	};
	call.cancel = () => {
		clearTimeout(pause);
		clearTimeout(longest);
		pause = longest = undefined;
	};
	call.flush = () => {
		if (pause === undefined) return;
		call.cancel();
		run();
	};
	return call;
}
