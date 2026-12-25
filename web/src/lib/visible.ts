/**
 * Something a tab holds only while it is looked at (the connection for its events), or asks
 * again and again: a hidden tab lets go of what it holds, asks nothing, and takes both up again
 * when it is shown.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */

/** How long a tab is hidden before it lets go: switching to another tab and back is none. */
export const HIDDEN_GRACE_MS = 5_000;

/**
 * Call `open` now if the tab shows, else `close`, and `open` whenever it shows again after
 * `close` was called; call `close` once the tab was hidden for `grace`. Returns the function that
 * ends the watch (it calls neither).
 */
export function whileVisible(
	open: () => void,
	close: () => void,
	grace: number = HIDDEN_GRACE_MS
): () => void {
	let timer: ReturnType<typeof setTimeout> | undefined;
	let held = false;
	const take = () => {
		held = true;
		open();
	};
	const change = () => {
		clearTimeout(timer);
		if (document.visibilityState === 'hidden') {
			timer = setTimeout(() => {
				if (!held) return;
				held = false;
				close();
			}, grace);
		} else if (!held) {
			take();
		}
	};
	if (document.visibilityState === 'hidden') close();
	else take();
	document.addEventListener('visibilitychange', change);
	return () => {
		clearTimeout(timer);
		document.removeEventListener('visibilitychange', change);
	};
}

/** Call `run` now if the tab shows, every `ms` while it does, and at once when it shows again.
 * Returns the function that ends it. */
export function pollWhileVisible(run: () => unknown, ms: number): () => void {
	let timer: ReturnType<typeof setInterval> | undefined;
	const end = whileVisible(
		() => {
			void run();
			timer = setInterval(() => void run(), ms);
		},
		() => clearInterval(timer),
		0
	);
	return () => {
		end();
		clearInterval(timer);
	};
}
