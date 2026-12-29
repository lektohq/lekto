/**
 * What the service worker (`src/service-worker/index.ts`) does with a request, as a pure function.
 * The rule of the app (web/DESIGN.md, "App"): nothing the API answers is ever kept on the device,
 * only the files of the app itself.
 *
 * - `network`: to the network, untouched, nothing kept. Every request to the API, every method
 *   but GET, other origins, the version check, PDF.js's decoders and fonts, the service worker.
 * - `file`: a file of the app, from the cache, else from the network and then kept. Files below
 *   `_app/immutable/` carry a hash in their name and never change; the others (`shell`) belong
 *   to one version of the app, whose cache goes with it.
 * - `page`: a page of the app, from the network; without a connection the app's page from the
 *   cache, which then says it is offline. The same when a proxy answers for a Lekto that is not
 *   there (`unreachable`).
 * - `share`: files another app shares with the installed one (the manifest's `share_target`,
 *   `POST <base>/share`): kept until the page `<base>/share` hands them to the upload.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
export type Strategy = 'network' | 'file' | 'page' | 'share';

export interface RequestLike {
	url: string;
	method: string;
	mode: string;
}

/** The address under which the app's page is kept (the API answers it with `index.html`). */
export function pageKey(base: string): string {
	return `${base}/`;
}

export function strategy(
	request: RequestLike,
	origin: string,
	base: string,
	shell: ReadonlySet<string>
): Strategy {
	const url = new URL(request.url);
	if (url.origin !== origin) return 'network';
	const path = url.pathname;
	if (request.method === 'POST' && path === sharePath(base)) return 'share';
	if (request.method !== 'GET') return 'network';
	if (path === '/api' || path.startsWith('/api/')) return 'network';
	if (path !== base && !path.startsWith(`${base}/`)) return 'network';
	if (request.mode === 'navigate') return 'page';
	if (path.startsWith(`${base}/_app/immutable/`)) return 'file';
	if (shell.has(path)) return 'file';
	return 'network';
}

/** Whether an answer comes from a proxy in front of a Lekto that is not there (it restarts
 * after an update), not from Lekto: 502, 503 or 504 (Caddy, nginx), and any other 5xx that is
 * no JSON (Traefik answers a plain 500 while its service is empty). Lekto's own failure always
 * carries its problem details as JSON (`rest/problems.py`). For a page of the app that is the
 * same as no connection: the app's own page says so and tries again. */
export function unreachable(status: number, contentType: string | null = null): boolean {
	if (status === 502 || status === 503 || status === 504) return true;
	return status >= 500 && !(contentType ?? '').includes('json');
}

/** The addresses of the files of `static/` the worker keeps (`$app/manifest`'s `assets`, given
 * relative to the base), without PDF.js's decoders, fonts and maps. */
export function shellPaths(assets: readonly string[], base: string): string[] {
	return assets
		.map((path) => `${base}/${path.replace(/^\/+/, '')}`)
		.filter((path) => !path.startsWith(`${base}/pdfjs/`));
}

/** The files the page loads before anything else (`modulepreload`, style sheets): kept when the
 * app is installed. */
export function pageFiles(html: string, base: string): string[] {
	const found = new Set<string>();
	for (const match of html.matchAll(/<link\b[^>]*\bhref="([^"]+)"[^>]*>/g)) {
		const href = match[1];
		if (href.startsWith(`${base}/_app/immutable/`)) found.add(href);
	}
	return [...found];
}

/** The files of the app among loaded addresses (`performance` entries of the page): the page
 * hands them to the service worker once it is in control: what loaded before is kept too. */
export function appFiles(urls: readonly string[], origin: string, base: string): string[] {
	const found = new Set<string>();
	for (const href of urls) {
		let url: URL;
		try {
			url = new URL(href);
		} catch {
			continue;
		}
		if (url.origin === origin && url.pathname.startsWith(`${base}/_app/immutable/`)) {
			found.add(url.pathname);
		}
	}
	return [...found];
}

/** How every cache of the app begins, one per version and the one of the shared files. */
export const CACHE_PREFIX = 'lekto-';

/** Shared files wait in their own cache, not in the one of a version: an update in between
 * keeps them. */
export const SHARED_CACHE = `${CACHE_PREFIX}shared`;

/** The cache of the note about this device's notifications (`lib/push-subscription.ts`): it too
 * stays when a new version takes over. */
export const DEVICE_CACHE = `${CACHE_PREFIX}device`;

/** The address of that note. */
export function deviceKey(base: string): string {
	return `${base}/push-device`;
}

/** What is noted with a shared file that is kept: its name (encoded for a URL), when its share
 * came and its size; and in the note beside the files (`ownerKey`) the user they belong to. */
export const SHARE_HEADERS = {
	name: 'x-lekto-name',
	kept: 'x-lekto-kept',
	size: 'x-lekto-size',
	owner: 'x-lekto-owner'
} as const;

/** How long shared files wait for the page that uploads them. */
export const SHARED_FOR_MS = 60 * 60 * 1000;

/** How much shared files may wait on the device, all shares together. */
export const SHARED_MAX_FILES = 50;
export const SHARED_MAX_BYTES = 500 * 1024 * 1024;

/** The files of a new share that are kept: in their order, as many as fit the limits. One too
 * large for the bytes left is skipped, and a smaller one after it still taken. */
export function fittingFiles<T extends { size: number }>(files: readonly T[]): T[] {
	const kept: T[] = [];
	let bytes = 0;
	for (const file of files) {
		if (kept.length === SHARED_MAX_FILES) break;
		if (bytes + file.size > SHARED_MAX_BYTES) continue;
		kept.push(file);
		bytes += file.size;
	}
	return kept;
}

/** The page a new share goes to: its id and, where the limits left files of it out, how many
 * (`left`, a count that names no file), for the page to say so (web/DESIGN.md, "App"). */
export function shareAddress(base: string, id: string, left: number): string {
	const address = `${sharePath(base)}?id=${id}`;
	return left > 0 ? `${address}&left=${left}` : address;
}

/** How many files of a share the limits left out, as its address says; 0 where it says none. */
export function leftOut(params: { get(name: string): string | null }): number {
	const left = params.get('left') ?? '';
	return /^[1-9]\d{0,5}$/.test(left) ? Number(left) : 0;
}

/** The page a share goes to that the device could not keep, for it to say so. */
export function unkeptAddress(base: string): string {
	return `${sharePath(base)}?unkept`;
}

/** Whether an address says that the device could not keep a share. */
export function isUnkept(params: { has(name: string): boolean }): boolean {
	return params.has('unkept');
}

/** Whether an address says that a share came to Lekto itself (`rest/ui.py`), which keeps none:
 * there was no service worker on the device. */
export function isMissed(params: { has(name: string): boolean }): boolean {
	return params.has('missed');
}

/** A share as the device keeps it: when it came, its files and their bytes, and the user it
 * belongs to; null until the app has seen it with someone signed in. */
export interface KeptShare {
	id: string;
	kept: number;
	files: number;
	bytes: number;
	owner: string | null;
}

/** A kept address of the shared files, with the headers the cache answered for it
 * (`SHARE_HEADERS`), or null where it had no answer. */
export interface KeptEntry<R> {
	request: R;
	path: string;
	headers: { get(name: string): string | null } | null;
}

/** A share with the requests of its files and of the note that says whose they are. */
export interface FoundShare<R> {
	share: KeptShare;
	files: R[];
	note: R | null;
}

/**
 * The shares among the kept addresses, by their id. An address without an answer is skipped. An
 * address of no share (none should be there) counts as a share of its own, without a time it
 * came, and goes.
 */
export function groupShares<R>(
	entries: readonly KeptEntry<R>[],
	base: string
): Map<string, FoundShare<R>> {
	const shares = new Map<string, FoundShare<R>>();
	for (const { request, path, headers } of entries) {
		if (headers === null) continue;
		const id = shareOf(path, base) ?? path;
		const found = shares.get(id) ?? {
			share: { id, kept: Infinity, files: 0, bytes: 0, owner: null },
			files: [],
			note: null
		};
		if (path === ownerKey(base, id)) {
			found.share.owner = headers.get(SHARE_HEADERS.owner);
			found.note = request;
		} else {
			found.share.kept = Math.min(found.share.kept, Number(headers.get(SHARE_HEADERS.kept) ?? 0));
			found.share.files += 1;
			found.share.bytes += Number(headers.get(SHARE_HEADERS.size) ?? 0);
			found.files.push(request);
		}
		shares.set(id, found);
	}
	return shares;
}

/** For whom the shares on the device are looked after. */
export interface Tending {
	/** The share that just came: it stays, others make room for it. */
	newest?: string | null;
	/** Who is signed in: what belongs to someone else goes. */
	user?: string | null;
}

/** The shares that go: those past their hour, those of someone else than `user` and those whose
 * files are all gone, then the oldest while all together hold more than the limits. */
export function sharesToForget(
	shares: readonly KeptShare[],
	now: number,
	{ newest = null, user = null }: Tending = {}
): string[] {
	const goes = ({ kept, files, owner }: KeptShare) =>
		files === 0 ||
		now - kept > SHARED_FOR_MS ||
		(user !== null && owner !== null && owner !== user);
	const gone = new Set(shares.filter(goes).map((share) => share.id));
	const left = shares.filter((share) => !gone.has(share.id));
	let files = left.reduce((sum, share) => sum + share.files, 0);
	let bytes = left.reduce((sum, share) => sum + share.bytes, 0);
	for (const share of left.toSorted((a, b) => a.kept - b.kept)) {
		if (files <= SHARED_MAX_FILES && bytes <= SHARED_MAX_BYTES) break;
		if (share.id === newest) continue;
		gone.add(share.id);
		files -= share.files;
		bytes -= share.bytes;
	}
	return [...gone];
}

/** The id of the share a kept address belongs to; null for another address. */
export function shareOf(path: string, base: string): string | null {
	const prefix = `${sharePath(base)}/`;
	if (!path.startsWith(prefix)) return null;
	const match = /^([0-9a-f-]{36})\/(?:\d+|owner)$/.exec(path.slice(prefix.length));
	return match ? match[1] : null;
}

/** The share target's address, and the page that takes the files over. */
export function sharePath(base: string): string {
	return `${base}/share`;
}

/** The address under which the `index`-th file of a share is kept; `id` is random and names
 * nothing (web/DESIGN.md, "No plain data in addresses"). */
export function sharedKey(base: string, id: string, index: number): string {
	return `${sharePath(base)}/${id}/${index}`;
}

/** The address of the note beside the files of a share that says whose they are. */
export function ownerKey(base: string, id: string): string {
	return `${sharePath(base)}/${id}/owner`;
}
