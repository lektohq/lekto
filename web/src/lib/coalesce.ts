/**
 * `coalesced(run)` runs `run` once, `wait` ms after the last of a burst of calls, instead of
 * once for each.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
export function coalesced(run: () => void, wait = 300): { (): void; cancel(): void } {
	let timer: ReturnType<typeof setTimeout> | undefined;
	const call = () => {
		clearTimeout(timer);
		timer = setTimeout(run, wait);
	};
	call.cancel = () => clearTimeout(timer);
	return call;
}
