/**
 * What the service worker (`src/service-worker/index.ts`) does with a request. A pure function, so that
 * the rule of the app (web/DESIGN.md, "App") has a test of its own: nothing the API answers is
 * ever kept on the device, only the files of the app itself.
 *
 * - `network`: to the network, untouched, nothing kept. Every request to the API, every method
 *   but GET, other origins, the version check, PDF.js's decoders and fonts, the service worker.
 * - `file`: a file of the app, from the cache, else from the network and then kept. Files below
 *   `_app/immutable/` carry a hash in their name and never change; the others (`shell`) belong
 *   to one version of the app, whose cache goes with it.
 * - `page`: a page of the app, from the network, so that a reload always gets the newest app;
 *   without a connection the app's page from the cache, which then says it is offline. The same
 *   when a proxy answers for a Lekto that is not there (`unreachable`).
 * - `share`: files another app shares with the installed one (the manifest's `share_target`,
 *   `POST <base>/share`): kept until the page `<base>/share` hands them to the upload.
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
 * same as no connection: the proxy's error page has no way back in the installed app (no
 * reload button, no address bar), the app's own page says so and tries again. */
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
 * app is installed, so that it starts without a connection. */
export function pageFiles(html: string, base: string): string[] {
	const found = new Set<string>();
	for (const match of html.matchAll(/<link\b[^>]*\bhref="([^"]+)"[^>]*>/g)) {
		const href = match[1];
		if (href.startsWith(`${base}/_app/immutable/`)) found.add(href);
	}
	return [...found];
}

/** The files of the app among loaded addresses (`performance` entries of the page): the page
 * hands them to the service worker once it is in control, so that what loaded before is kept
 * too. */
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

/** Shared files wait in their own cache, not in the one of a version: an update in between
 * keeps them. */
export const SHARED_CACHE = 'lekto-shared';

/** How long shared files wait for the page that uploads them. */
export const SHARED_FOR_MS = 60 * 60 * 1000;

/** How much shared files may wait on the device, all shares together: any website can post files
 * to the share target, also from a hidden frame and again and again (WX-01). */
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
 * (`left`, a count that names no file), so that the page says so (web/DESIGN.md, "App"). */
export function shareAddress(base: string, id: string, left: number): string {
	const address = `${sharePath(base)}?id=${id}`;
	return left > 0 ? `${address}&left=${left}` : address;
}

/** How many files of a share the limits left out, as its address says; 0 where it says none. */
export function leftOut(params: { get(name: string): string | null }): number {
	const left = params.get('left') ?? '';
	return /^[1-9]\d{0,5}$/.test(left) ? Number(left) : 0;
}

/** A share as the worker keeps it: when it came, its files and their bytes. */
export interface KeptShare {
	id: string;
	kept: number;
	files: number;
	bytes: number;
}

/** A kept address of the shared files, with the headers the cache answered for it (when its
 * share came, `x-lekto-kept`, and its size, `x-lekto-size`), or null where it had no answer. */
export interface KeptEntry<R> {
	request: R;
	path: string;
	headers: { get(name: string): string | null } | null;
}

/**
 * The shares among the kept addresses, by their id, each with the requests of its files. An
 * address without an answer is skipped: the page removes a file once its upload has a result,
 * also between the worker listing the cache and reading it, and counted with no time it would
 * make its share look past its hour, so that the share's other files went too (WR-03). An
 * address of no share (only `share` writes to this cache, so none should be there) counts as a
 * share of its own, without a time it came, and goes.
 */
export function groupShares<R>(
	entries: readonly KeptEntry<R>[],
	base: string
): Map<string, { share: KeptShare; requests: R[] }> {
	const shares = new Map<string, { share: KeptShare; requests: R[] }>();
	for (const { request, path, headers } of entries) {
		if (headers === null) continue;
		const id = shareOf(path, base) ?? path;
		const found = shares.get(id) ?? {
			share: { id, kept: Infinity, files: 0, bytes: 0 },
			requests: []
		};
		found.share.kept = Math.min(found.share.kept, Number(headers.get('x-lekto-kept') ?? 0));
		found.share.files += 1;
		found.share.bytes += Number(headers.get('x-lekto-size') ?? 0);
		found.requests.push(request);
		shares.set(id, found);
	}
	return shares;
}

/** The shares that go: those past their hour, then the oldest while all together hold more
 * than the limits. `newest`, the share that just came, stays: its page is about to ask. */
export function sharesToForget(
	shares: readonly KeptShare[],
	newest: string | null,
	now: number
): string[] {
	const gone = new Set(
		shares
			.filter((share) => share.id !== newest && now - share.kept > SHARED_FOR_MS)
			.map((s) => s.id)
	);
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
	const match = /^([0-9a-f-]{36})\/\d+$/.exec(path.slice(prefix.length));
	return match ? match[1] : null;
}

/** The share target's address, and the page that takes the files over. */
export function sharePath(base: string): string {
	return `${base}/share`;
}

/** A share's id: random, it names nothing (web/DESIGN.md, "No plain data in addresses"). */
export function isShareId(id: string | null): id is string {
	return id !== null && /^[0-9a-f-]{36}$/.test(id);
}

/** The address under which the `index`-th file of a share is kept. */
export function sharedKey(base: string, id: string, index: number): string {
	return `${sharePath(base)}/${id}/${index}`;
}

/** Whether a kept address belongs to a share. */
export function belongsTo(path: string, base: string, id: string): boolean {
	return path.startsWith(`${sharePath(base)}/${id}/`);
}
