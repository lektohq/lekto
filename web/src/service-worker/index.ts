// The service worker of the installed app (web/DESIGN.md, "App"). It keeps the files of one
// version of the app and nothing else: what the API answers never lands on the device
// (`lib/app-cache.ts`). A new version waits until the person reloads (`lib/app-update.ts`).
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.

import { version } from '$app/env';
import { assets } from '$app/manifest';
import { self as worker } from '$app/service-worker';
import {
	appFiles,
	DEVICE_CACHE,
	pageFiles,
	pageKey,
	fittingFiles,
	SHARED_CACHE,
	shareAddress,
	shellPaths,
	strategy,
	unkeptAddress,
	unreachable,
	CACHE_PREFIX
} from '#lib/app-cache.ts';
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import { setSessionHooks } from '#lib/api/fetch.ts';
import { askToOpen } from '#lib/app-open.ts';
import { BASE as base } from '#lib/base.ts';
import { moveDevice, ownDevice, subscribeWith } from '#lib/push-subscription.ts';
import { pushPayload, pushText } from '#lib/push-text.ts';
import { keepShare, tendShares } from '#lib/shared-files.ts';
import { messageIn, type VersionAnswer } from '#lib/worker-messages.ts';

const CACHE = `${CACHE_PREFIX}${version}`;
/** What stays when this version takes over. */
const KEPT = new Set([CACHE, SHARED_CACHE, DEVICE_CACHE]);
const PAGE = pageKey(base);
// The small files of `static/`; PDF.js's decoders, fonts and maps come from the network.
const SHELL = new Set(
	shellPaths(
		assets.map((file) => file.path),
		base
	)
);

worker.addEventListener('install', (event) => {
	event.waitUntil(
		(async () => {
			const cache = await caches.open(CACHE);
			const page = await fetch(PAGE, { cache: 'no-cache' });
			if (!page.ok) throw new Error(`the app's page answered ${page.status}`);
			const html = await page.clone().text();
			await cache.put(PAGE, page);
			await cache.addAll([...SHELL, ...pageFiles(html, base)]);
		})()
	);
});

worker.addEventListener('activate', (event) => {
	event.waitUntil(
		(async () => {
			for (const key of await caches.keys()) {
				if (!KEPT.has(key) && key.startsWith(CACHE_PREFIX)) {
					await caches.delete(key);
				}
			}
			await tendShares();
			// The first version takes the open pages over at once; a later one comes only when the
			// person reloads.
			await worker.clients.claim();
		})()
	);
});

worker.addEventListener('message', (event) => {
	const message = messageIn(event.data);
	if (message.type === 'version') {
		event.ports[0]?.postMessage({ version } satisfies VersionAnswer);
	} else if (message.type === 'skip-waiting') {
		void worker.skipWaiting();
	} else if (message.type === 'keep' && Array.isArray(message.urls)) {
		event.waitUntil(keep(appFiles(message.urls as string[], worker.location.origin, base)));
	}
});

/** Keep the files of the app the page loaded before this worker was in control. */
async function keep(paths: string[]): Promise<void> {
	const cache = await caches.open(CACHE);
	for (const path of paths) {
		if (await cache.match(path)) continue;
		try {
			const response = await fetch(path);
			if (response.ok) await cache.put(path, response);
		} catch {
			// Offline again: the next start tries anew.
		}
	}
}

worker.addEventListener('fetch', (event) => {
	const request = event.request;
	switch (strategy(request, worker.location.origin, base, SHELL)) {
		case 'file':
			event.respondWith(file(event));
			break;
		case 'page':
			event.respondWith(page(request));
			break;
		case 'share':
			event.respondWith(share(request));
			break;
		case 'network':
			// Not handled: the browser fetches it as if there were no service worker.
			break;
	}
});

/** The answer does not hang on keeping the file: a device without room keeps no more of them,
 * and the app goes on from the network. */
async function file(event: FetchEvent): Promise<Response> {
	const cache = await caches.open(CACHE);
	const kept = await cache.match(event.request);
	if (kept) return kept;
	const response = await fetch(event.request);
	if (response.ok) {
		event.waitUntil(cache.put(event.request, response.clone()).catch(() => undefined));
	}
	return response;
}

async function page(request: Request): Promise<Response> {
	const kept = async () => (await caches.open(CACHE)).match(PAGE);
	let response: Response;
	try {
		response = await fetch(request);
	} catch (error) {
		const page = await kept();
		if (page) return page;
		throw error;
	}
	// A proxy answering for a Lekto that is not there: the app's page, as without a connection.
	if (unreachable(response.status, response.headers.get('content-type'))) {
		return (await kept()) ?? response;
	}
	return response;
}

/** Files another app shared (Android's share sheet, the manifest's `share_target`): kept under a
 * random id until the page `<base>/share` uploads them, at most an hour, and as many as fit the
 * limits of the device (`SHARED_MAX_FILES`, `SHARED_MAX_BYTES`; the oldest shares go first);
 * the page names how many did not, or that the device could keep none. */
async function share(request: Request): Promise<Response> {
	const form = await request.formData();
	const given = form.getAll('files').filter((item): item is File => item instanceof File);
	const files = fittingFiles(given);
	const id = crypto.randomUUID();
	let to = shareAddress(base, id, given.length - files.length);
	try {
		// What is past its hour makes room first; what is beyond the limits goes once the new
		// share lies there.
		await tendShares();
		await keepShare(id, files);
		await tendShares({ newest: id });
	} catch {
		to = unkeptAddress(base);
	}
	return Response.redirect(new URL(to, worker.location.origin), 303);
}

/** A notification from Lekto (`services.push`): data, worded in the device's language. Every push
 * shows one; the app's icon gets the number of the inbox. */
worker.addEventListener('push', (event) => {
	event.waitUntil(show(event.data));
});

async function show(data: PushMessageData | null): Promise<void> {
	const payload = pushPayload(data, base);
	const { title, body } = pushText(payload);
	const badge = payload.badge;
	const navigator = worker.navigator as WorkerNavigator & {
		setAppBadge?: (count?: number) => Promise<void>;
		clearAppBadge?: () => Promise<void>;
	};
	if (typeof badge === 'number') {
		await (badge > 0 ? navigator.setAppBadge?.(badge) : navigator.clearAppBadge?.())?.catch(
			() => undefined
		);
	}
	await worker.registration.showNotification(title, {
		body,
		tag: payload.tag ?? undefined,
		icon: `${base}/icon-192.png`,
		data: { url: payload.url }
	});
}

/** The browser gave this device's subscription another address, or none and takes a new one: the
 * server learns it. What does not work now (no connection, nobody signed in) the next start of
 * the app does (`settleSubscription`). */
worker.addEventListener('pushsubscriptionchange', (event) => {
	event.waitUntil(renew(event.newSubscription ?? null).catch(() => undefined));
});

async function renew(renewed: PushSubscription | null): Promise<void> {
	const own = await ownDevice();
	if (!own) return;
	const me = await unwrap(api.GET('/api/v1/auth/me'));
	if (me.user.id !== own.user) return;
	setSessionHooks({
		csrfToken: () => me.csrf_token ?? null,
		refreshCsrfToken: async () => null,
		unauthorized: () => undefined,
		rightRefused: () => undefined
	});
	const manager = worker.registration.pushManager;
	const { public_key: key } = await unwrap(api.GET('/api/v1/push'));
	const subscription =
		renewed ??
		(await manager.getSubscription()) ??
		(key ? await subscribeWith(manager, key) : null);
	if (subscription) await moveDevice(own, subscription);
}

/** A tap opens what it is about: in an open window of the app, else a new one. */
worker.addEventListener('notificationclick', (event) => {
	event.notification.close();
	const target = new URL(
		String((event.notification.data as { url?: string } | null)?.url ?? `${base}/`),
		worker.location.origin
	);
	if (target.origin !== worker.location.origin) return;
	event.waitUntil(open(target.href));
});

async function open(url: string): Promise<void> {
	const windows = await worker.clients.matchAll({ type: 'window', includeUncontrolled: true });
	const app = windows.find((client) => new URL(client.url).pathname.startsWith(`${base}/`));
	if (!app) {
		await worker.clients.openWindow(url);
		return;
	}
	await app.focus();
	// The app goes there itself, through its router (`lib/app-open.ts`). A window that does not
	// answer is loaded; one this worker does not control gets a window of its own.
	if (await askToOpen(app, url)) return;
	await app.navigate(url).catch(() => worker.clients.openWindow(url));
}
