/**
 * The files another app shared with the installed one (web/DESIGN.md, "App"), as they lie on the
 * device: the service worker keeps each share under its id, the page `/share` shows what waits
 * and asks before anything is uploaded. Reading leaves the files where they are. A file leaves
 * the device once its upload has a result (`forgetSharedFile`), a share the person discards at
 * once (`forgetShared`), and every share when its hour is over, when someone else signs in
 * (`tendShares`) or when the person signs out (`forgetAllShared`).
 *
 * Why it is built so: `.knowledge/architecture/pwa-and-push.md`.
 */
import {
	type FoundShare,
	groupShares,
	type KeptEntry,
	type KeptShare,
	ownerKey,
	SHARE_HEADERS,
	SHARED_CACHE,
	sharedKey,
	sharesToForget,
	type Tending
} from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';

/** A share that waits on the device: when it came, and its files in the order they came. */
export interface Share {
	id: string;
	kept: number;
	files: File[];
}

interface OnDevice {
	cache: Cache;
	shares: Map<string, FoundShare<Request>>;
}

/** Where a file read from a share lies on the device, to remove that one alone. */
const PLACES = new WeakMap<File, { cache: Cache; request: Request }>();

/** What was shared with this device; null where nothing ever was, or the browser keeps nothing. */
async function onDevice(): Promise<OnDevice | null> {
	if (!('caches' in globalThis) || !(await caches.has(SHARED_CACHE))) return null;
	const cache = await caches.open(SHARED_CACHE);
	const entries: KeptEntry<Request>[] = [];
	for (const request of await cache.keys()) {
		const headers = (await cache.match(request))?.headers ?? null;
		entries.push({ request, path: new URL(request.url).pathname, headers });
	}
	return { cache, shares: groupShares(entries, BASE) };
}

async function remove({ cache, shares }: OnDevice, id: string): Promise<void> {
	const { files = [], note = null } = shares.get(id) ?? {};
	await Promise.all([...files, ...(note ? [note] : [])].map((request) => cache.delete(request)));
	shares.delete(id);
}

/** Remove what is not to stay (`sharesToForget`), and note whose the rest is: a share the app
 * has not seen yet belongs to who is signed in. Without room for the note the files are there
 * all the same, and the next look notes it. Returns what stays. */
async function tended(who: Tending): Promise<OnDevice | null> {
	const found = await onDevice();
	if (!found) return null;
	const all = [...found.shares.values()].map(({ share }) => share);
	for (const id of sharesToForget(all, Date.now(), who)) await remove(found, id);
	if (who.user) {
		for (const { share } of found.shares.values()) {
			if (share.owner !== null) continue;
			const note = new Response(null, { headers: { [SHARE_HEADERS.owner]: who.user } });
			await found.cache.put(ownerKey(BASE, share.id), note).catch(() => undefined);
		}
	}
	return found;
}

/** Look after the shares on the device: when the app starts, comes to the front or someone signs
 * in, and in the service worker when it starts and when a share came. */
export async function tendShares(who: Tending = {}): Promise<void> {
	await tended(who);
}

/** Keep the files of a new share on the device: all of them or, where there is no room for that,
 * none. Then it throws. */
export async function keepShare(id: string, files: readonly File[]): Promise<void> {
	const cache = await caches.open(SHARED_CACHE);
	const now = String(Date.now());
	try {
		// One after the other: once one fails, no other is still on its way to the device.
		for (const [index, file] of files.entries()) {
			const headers = {
				'content-type': file.type || 'application/octet-stream',
				[SHARE_HEADERS.name]: encodeURIComponent(file.name),
				[SHARE_HEADERS.kept]: now,
				[SHARE_HEADERS.size]: String(file.size)
			};
			await cache.put(sharedKey(BASE, id, index), new Response(file, { headers }));
		}
	} catch (error) {
		await forgetShared(id);
		throw error;
	}
}

/** What waits for `user`, the newest first, without reading the files. */
export async function waitingShares(user: string): Promise<KeptShare[]> {
	const found = await tended({ user });
	return [...(found?.shares.values() ?? [])]
		.map(({ share }) => share)
		.sort((a, b) => b.kept - a.kept);
}

/** What waits for `user`, the newest first, with the files. */
export async function readShares(user: string): Promise<Share[]> {
	const found = await tended({ user });
	const shares: Share[] = [];
	for (const { share, files } of found?.shares.values() ?? []) {
		const read: File[] = [];
		for (const request of files.toSorted((a, b) => place(a) - place(b))) {
			const file = await fileAt(found!.cache, request);
			if (file) read.push(file);
		}
		if (read.length > 0) shares.push({ id: share.id, kept: share.kept, files: read });
	}
	return shares.sort((a, b) => b.kept - a.kept);
}

/** The place of a file in its share, the last part of its address (`sharedKey`). */
const place = (request: Request) => Number(new URL(request.url).pathname.split('/').pop());

/** The file kept at `request`; null where it is gone by now. */
async function fileAt(cache: Cache, request: Request): Promise<File | null> {
	const response = await cache.match(request);
	if (!response) return null;
	const blob = await response.blob();
	const name = decodeURIComponent(response.headers.get(SHARE_HEADERS.name) ?? 'file');
	const file = new File([blob], name, { type: blob.type });
	PLACES.set(file, { cache, request });
	return file;
}

/** Remove one file of a share from the device: its upload has a result. Nothing for a file
 * that was not read from a share. */
export async function forgetSharedFile(file: File): Promise<void> {
	const kept = PLACES.get(file);
	if (kept) await kept.cache.delete(kept.request);
}

/** Remove a share from the device: the person discarded it. */
export async function forgetShared(id: string): Promise<void> {
	const found = await onDevice();
	if (found) await remove(found, id);
}

/** Remove everything that was shared with this device: the person signs out. */
export async function forgetAllShared(): Promise<void> {
	if ('caches' in globalThis) await caches.delete(SHARED_CACHE);
}
