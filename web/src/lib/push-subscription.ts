/**
 * This device among those that get notifications (`/push/devices`), as the page and the service
 * worker both deal with it (web/DESIGN.md, "App"). A browser may give a subscription another
 * address at any time. The device therefore notes for whom it was switched on and under which
 * address, where the worker reads it too: the new address takes the place of the old one, and
 * does not pass for the subscription of someone else.
 *
 * Why it is built so: `.knowledge/architecture/pwa-and-push.md`.
 */
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';
import { DEVICE_CACHE, deviceKey } from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';

/** What the device notes: whose notifications it gets, under which address, and how the server
 * calls it. */
export interface OwnDevice {
	user: string;
	endpoint: string;
	name: string;
	locale: components['schemas']['PushDeviceIn']['locale'];
}

/** The note; null where there is none, or the browser keeps nothing. */
export async function ownDevice(): Promise<OwnDevice | null> {
	if (!('caches' in globalThis) || !(await caches.has(DEVICE_CACHE))) return null;
	const note = await (await caches.open(DEVICE_CACHE)).match(deviceKey(BASE));
	return note ? ((await note.json()) as OwnDevice) : null;
}

/** Note `own`; null forgets it. Never throws: where the browser keeps nothing or has no room,
 * notifications work all the same, up to the day the address changes. */
export async function noteDevice(own: OwnDevice | null): Promise<void> {
	try {
		if (own === null) await caches.delete(DEVICE_CACHE);
		else await (await caches.open(DEVICE_CACHE)).put(deviceKey(BASE), Response.json(own));
	} catch {
		// Without the note.
	}
}

/** A base64url key as the bytes `applicationServerKey` takes. */
export function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
	const base64 = base64url.replace(/-/g, '+').replace(/_/g, '/');
	const raw = atob(base64 + '='.repeat((4 - (base64.length % 4)) % 4));
	return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

/** Subscribe this browser with the server's key; it must have the person's leave. */
export function subscribeWith(manager: PushManager, publicKey: string): Promise<PushSubscription> {
	return manager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) });
}

/** Enter this device at the server under the address of `subscription`, and note it. */
export async function enterDevice(
	subscription: PushSubscription,
	{ user, name, locale }: Omit<OwnDevice, 'endpoint'>
): Promise<void> {
	const { endpoint } = subscription;
	const keys = subscription.toJSON().keys ?? {};
	await unwrap(
		api.POST('/api/v1/push/devices', {
			body: { endpoint, keys: { p256dh: keys.p256dh ?? '', auth: keys.auth ?? '' }, name, locale }
		})
	);
	await noteDevice({ user, endpoint, name, locale });
}

/** Remove the device of `endpoint` at the server, if the signed-in user has one there. */
export async function removeDevice(endpoint: string): Promise<void> {
	const devices = await unwrap(api.GET('/api/v1/push/devices'));
	const device = devices.find((device) => device.endpoint === endpoint);
	if (device) {
		await unwrap(api.DELETE('/api/v1/push/devices/{id}', { params: { path: { id: device.id } } }));
	}
}

/** The browser renewed the subscription of `own`: the device moves to its new address. It is
 * noted there only once it is entered; until then the next start tries again. */
export async function moveDevice(own: OwnDevice, subscription: PushSubscription): Promise<void> {
	await removeDevice(own.endpoint);
	await enterDevice(subscription, own);
}
