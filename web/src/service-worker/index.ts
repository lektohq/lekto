// The service worker of the installed app (web/DESIGN.md, "App"). It keeps the files of one
// version of the app, so that the app starts without a connection, and nothing else: what the
// API answers never lands on the device (`lib/app-cache.ts`). A new version waits until the
// person reloads (`lib/app-update.ts`).

import { version } from '$app/env';
import { assets } from '$app/manifest';
import { self as worker } from '$app/service-worker';
import {
	appFiles,
	pageFiles,
	pageKey,
	fittingFiles,
	type KeptShare,
	SHARED_CACHE,
	shareOf,
	sharedKey,
	sharesToForget,
	sharePath,
	shellPaths,
	strategy,
	unreachable
} from '#lib/app-cache.ts';
import { askToOpen } from '#lib/app-open.ts';
import { BASE as base } from '#lib/base.ts';
import { pushPayload, pushText } from '#lib/push-text.ts';

const CACHE = `lekto-${version}`;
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
				if (key !== CACHE && key !== SHARED_CACHE && key.startsWith('lekto-')) {
					await caches.delete(key);
				}
			}
			await forgetShares(null);
			// The first version takes the open pages over at once, so that what they load from
			// now on is kept; a later one comes only when the person reloads.
			await worker.clients.claim();
		})()
	);
});

worker.addEventListener('message', (event) => {
	const data = event.data as { type?: string; urls?: string[] } | null;
	if (data?.type === 'version') {
		event.ports[0]?.postMessage({ version });
	} else if (data?.type === 'skip-waiting') {
		void worker.skipWaiting();
	} else if (data?.type === 'keep' && Array.isArray(data.urls)) {
		event.waitUntil(keep(appFiles(data.urls, worker.location.origin, base)));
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
			event.respondWith(file(request));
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

async function file(request: Request): Promise<Response> {
	const cache = await caches.open(CACHE);
	const kept = await cache.match(request);
	if (kept) return kept;
	const response = await fetch(request);
	if (response.ok) await cache.put(request, response.clone());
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
 * limits of the device (`SHARED_MAX_FILES`, `SHARED_MAX_BYTES`; the oldest shares go first). */
async function share(request: Request): Promise<Response> {
	const form = await request.formData();
	const files = fittingFiles(
		form.getAll('files').filter((item): item is File => item instanceof File)
	);
	const id = crypto.randomUUID();
	const cache = await caches.open(SHARED_CACHE);
	const now = String(Date.now());
	await Promise.all(
		files.map((file, index) =>
			cache.put(
				sharedKey(base, id, index),
				new Response(file, {
					headers: {
						'content-type': file.type || 'application/octet-stream',
						'x-lekto-name': encodeURIComponent(file.name),
						'x-lekto-kept': now,
						'x-lekto-size': String(file.size)
					}
				})
			)
		)
	);
	await forgetShares(id);
	return Response.redirect(`${sharePath(base)}?id=${id}`, 303);
}

/** Remove the shares past their hour, then the oldest beyond the limits; `newest` (the share
 * that just came, none when the worker starts) stays. */
async function forgetShares(newest: string | null): Promise<void> {
	const cache = await caches.open(SHARED_CACHE);
	const requests = new Map<string, Request[]>();
	const shares = new Map<string, KeptShare>();
	for (const request of await cache.keys()) {
		// An address of no share (an older version's) counts as a share of its own.
		const id = shareOf(new URL(request.url).pathname, base) ?? request.url;
		const headers = (await cache.match(request))?.headers;
		const share = shares.get(id) ?? { id, kept: Infinity, files: 0, bytes: 0 };
		share.kept = Math.min(share.kept, Number(headers?.get('x-lekto-kept') ?? 0));
		share.files += 1;
		share.bytes += Number(headers?.get('x-lekto-size') ?? 0);
		shares.set(id, share);
		requests.set(id, [...(requests.get(id) ?? []), request]);
	}
	for (const id of sharesToForget([...shares.values()], newest, Date.now())) {
		await Promise.all((requests.get(id) ?? []).map((request) => cache.delete(request)));
	}
}

/** A notification from Lekto (`services.push`): data, worded in the device's language. On
 * iPhone and iPad every push must show one; the app's icon gets the number of the inbox. */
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
	// The app goes there itself, through its router (`lib/app-open.ts`): loading the address
	// would start it anew, end its uploads and ask about unsaved changes in the browser's
	// words. A window that does not answer is loaded; one this worker does not control
	// cannot be, and gets a window of its own.
	if (await askToOpen(app, url)) return;
	await app.navigate(url).catch(() => worker.clients.openWindow(url));
}
