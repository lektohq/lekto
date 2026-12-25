import { toast } from 'svelte-sonner';
import { dev, version } from '$app/env';
import { BASE } from '#lib/base.ts';
import { m } from '#lib/paraglide/messages.js';
import { unsaved } from '#lib/unsaved.svelte.ts';
import { ask, tell, type VersionAnswer } from '#lib/worker-messages.ts';

// The service worker (`src/service-worker/index.ts`) and the way to a new version (web/DESIGN.md,
// "App"): a new worker waits until the person taps "Neu laden" in a toast that stays; the X puts
// it off until the app starts the next time. What is unsaved asks before the new worker takes
// over.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.

/** How often a running app asks whether there is a new version, besides when it comes back to
 * the front. */
const CHECK_EVERY = 30 * 60 * 1000;
const TOAST = 'app-update';

type Reload = (registration: ServiceWorkerRegistration) => void;

/** Register the service worker and watch for new versions; nothing during `pnpm dev`. */
export function startAppUpdates(): void {
	if (dev || !('serviceWorker' in navigator)) return;
	const container = navigator.serviceWorker;
	let reloadAsked = false;
	container.addEventListener('controllerchange', () => {
		if (reloadAsked) window.location.reload();
	});
	/** Load the app anew once the waiting version has taken over. */
	const reload: Reload = ({ waiting }) => {
		reloadAsked = true;
		if (waiting) tell(waiting, { type: 'skip-waiting' });
		else window.location.reload();
	};
	container.register(`${BASE}/service-worker.js`, { scope: `${BASE}/` }).then(
		(registration: ServiceWorkerRegistration | undefined) => {
			// A browser that blocks workers may answer with nothing: the app works without one.
			if (!registration) return;
			watch(registration, reload);
			// What the page loaded before the worker was in control is kept, too.
			void container.ready.then(({ active }) => {
				const urls = performance.getEntriesByType('resource').map((entry) => entry.name);
				if (active) tell(active, { type: 'keep', urls });
			});
		},
		() => {
			// No service worker (plain HTTP, a private window): the app works without one.
		}
	);
}

function watch(registration: ServiceWorkerRegistration, reload: Reload): void {
	void offer(registration, reload);
	registration.addEventListener('updatefound', () => {
		const installing = registration.installing;
		installing?.addEventListener('statechange', () => {
			if (installing.state === 'installed') void offer(registration, reload);
		});
	});
	const check = () => void registration.update().catch(() => undefined);
	document.addEventListener('visibilitychange', () => {
		if (document.visibilityState === 'visible') check();
	});
	setInterval(check, CHECK_EVERY);
}

/** Offer the waiting version, unless this page already runs it (a reload fetched the newest
 * page): then the worker takes over without a word. */
async function offer(registration: ServiceWorkerRegistration, reload: Reload): Promise<void> {
	const waiting = registration.waiting;
	if (!waiting || !navigator.serviceWorker.controller) return;
	if ((await ask<VersionAnswer>(waiting, { type: 'version' }))?.version === version) {
		tell(waiting, { type: 'skip-waiting' });
		return;
	}
	toast(m.app_update_title(), {
		id: TOAST,
		duration: Number.POSITIVE_INFINITY,
		action: {
			label: m.app_update_reload(),
			onClick: (event) => {
				// The toast stays: it goes with the page, and one who keeps typing still has it.
				event.preventDefault();
				void unsaved.before(() => reload(registration));
			}
		}
	});
}
