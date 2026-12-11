/**
 * `coalesced(run)` runs `run` once, `wait` ms after the last of a burst of calls, instead of
 * once for each. `flush()` runs a call still waiting at once, `cancel()` drops it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
export function coalesced(
	run: () => void,
	wait = 300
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
