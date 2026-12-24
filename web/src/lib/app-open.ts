/**
 * A tap on a notification opens what it is about in the app that is already open (web/DESIGN.md,
 * "App"). The service worker asks the window to go there, and the app moves through its router:
 * nothing loads anew, uploads go on, and unsaved changes ask as they do on every way out. Only
 * a window that does not answer is loaded at the address. Both sides live here, neither with the
 * framework.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
import { ask, messageIn, type Listener } from '#lib/worker-messages.ts';

/**
 * The worker's half: ask `window` to go to `url`; whether it said it does. A window this
 * worker does not control, or an app that has not started, says nothing.
 */
export async function askToOpen(window: Listener, url: string, within?: number): Promise<boolean> {
	return (await ask(window, { type: 'open', url }, within)) !== null;
}

/** The path inside the app that `url` names; null for an address elsewhere. */
export function pathToOpen(url: unknown, origin: string, base: string): string | null {
	if (typeof url !== 'string') return null;
	try {
		const target = new URL(url, origin);
		const inside = target.pathname === base || target.pathname.startsWith(`${base}/`);
		return target.origin === origin && inside
			? `${target.pathname}${target.search}${target.hash}`
			: null;
	} catch {
		return null;
	}
}

/**
 * The app's half: hear the worker ask, answer, and go there with `go` (the router's `goto`).
 * Returns what ends the listening; does nothing in a browser without service workers.
 */
export function answerOpen(base: string, go: (path: string) => unknown): () => void {
	if (!('serviceWorker' in navigator)) return () => {};
	const container = navigator.serviceWorker;
	const heard = (event: MessageEvent) => {
		const message = messageIn(event.data);
		if (message.type !== 'open') return;
		const path = pathToOpen(message.url, location.origin, base);
		if (path === null) return;
		event.ports[0]?.postMessage({ taken: true });
		void go(path);
	};
	container.addEventListener('message', heard);
	return () => container.removeEventListener('message', heard);
}
