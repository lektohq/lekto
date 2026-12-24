/** How long a field waits after a key before it asks. */
export const TYPING_PAUSE_MS = 250;
/** How long a burst of events or changes may pause before what follows from it runs. */
export const BURST_PAUSE_MS = 300;
/** The same for what is dear to read or changes many rows: a whole list, the conditions of a
 * filter. */
export const LIST_PAUSE_MS = 400;

/**
 * `coalesced(run)` runs `run` once, `wait` ms after the last of a burst of calls, instead of
 * once for each. `flush()` runs a call still waiting at once, `cancel()` drops it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
export function coalesced(
	run: () => void,
	wait: number = BURST_PAUSE_MS
): { (): void; cancel(): void; flush(): void } {
	let timer: ReturnType<typeof setTimeout> | undefined;
	const call = () => {
		clearTimeout(timer);
		timer = setTimeout(() => {
			timer = undefined;
			run();
		}, wait);
	};
	call.cancel = () => {
		clearTimeout(timer);
		timer = undefined;
	};
	call.flush = () => {
		if (timer === undefined) return;
		call.cancel();
		run();
	};
	return call;
}
