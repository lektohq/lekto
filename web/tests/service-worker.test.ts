// The service worker itself (`src/service-worker/index.ts`), run in a browser of fakes: what it
// keeps and removes, what it answers without the network, and what becomes of shared files. The
// rules it follows are held beside their module (`lib/app-cache.test.ts`).
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
	CACHE_PREFIX,
	DEVICE_CACHE,
	isUnkept,
	pageKey,
	SHARED_CACHE,
	SHARED_FOR_MS,
	SHARED_MAX_FILES,
	sharedKey,
	sharePath,
	unkeptAddress
} from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import { CSRF_HEADER } from '#lib/api/fetch.ts';
import { keyBytes, noteDevice, ownDevice } from '#lib/push-subscription.ts';
import { keepShare } from '#lib/shared-files.ts';
import {
	fakeApi,
	noContent,
	problem,
	recording,
	type Routes,
	type Sent
} from '#lib/testing/api.ts';
import { fakeCaches, type FakeCaches } from '#lib/testing/caches.ts';
import { subscriptionAt } from '#lib/testing/browser.ts';
import { meOf } from '#lib/testing/session.ts';
import { fixedDate } from '#lib/testing/time.ts';
import { pushDeviceOf } from '#lib/testing/users.ts';

/** The file under test, by a name TypeScript does not follow: a worker has types of its own. */
const WORKER = '../src/service-worker/index.ts';
const NOW = `${CACHE_PREFIX}v2`;
const PAGE = pageKey(BASE);
const CHUNK = `${BASE}/_app/immutable/chunks/one.js`;
const ID = '0b0e7c1e-2f2a-4d67-9a43-6f1f0c2d9e11';

type Listener = (event: object) => void;
/** The worker's own world (`self`), made anew for each test. */
const worker = vi.hoisted(() => ({}));
let listeners: Map<string, Listener>;
vi.mock('$app/service-worker', () => ({ self: worker }));
vi.mock('$app/env', () => ({ version: 'v2' }));
vi.mock('$app/manifest', () => ({
	assets: [{ path: 'favicon.svg' }, { path: 'pdfjs/wasm/openjpeg.wasm' }]
}));

let device: FakeCaches;
const network = vi.fn<(request: RequestInfo | URL) => Promise<Response>>();
/** What the network answers, by the path; anything else is not found. */
let site: Record<string, () => Response>;

beforeEach(async () => {
	device = fakeCaches();
	site = {};
	network.mockReset().mockImplementation(async (request) => {
		const url = new URL(
			typeof request === 'object' && 'url' in request ? request.url : request,
			location.origin
		);
		return (site[url.pathname] ?? (() => new Response('', { status: 404 })))();
	});
	vi.stubGlobal('fetch', network);
	listeners = new Map();
	Object.assign(worker, {
		location: { origin: location.origin },
		clients: { claim: vi.fn(async () => {}), matchAll: vi.fn(async () => []), openWindow: vi.fn() },
		registration: { showNotification: vi.fn(async () => {}) },
		navigator: { setAppBadge: vi.fn(async () => {}), clearAppBadge: vi.fn(async () => {}) },
		addEventListener: (type: string, listener: Listener) => void listeners.set(type, listener),
		skipWaiting: vi.fn(async () => {})
	});
	vi.resetModules();
	await import(/* @vite-ignore */ WORKER);
});

/** An event of the browser at the worker: what it answers, and what it still does behind that. */
async function fire(type: string, event: object = {}) {
	const work: Promise<unknown>[] = [];
	let answer: Promise<Response> | undefined;
	listeners.get(type)!({
		...event,
		waitUntil: (promise: Promise<unknown>) => void work.push(promise),
		respondWith: (promise: Promise<Response>) => void (answer = promise)
	});
	const response = await answer;
	await Promise.all(work);
	return response;
}

/** The page asks for a file of the app, or the browser for a page of it (`navigate`). */
const ask = (path: string, mode: 'cors' | 'navigate' = 'cors') => {
	const url = new URL(path, location.origin).href;
	const request = mode === 'navigate' ? { url, method: 'GET', mode } : new Request(url);
	return fire('fetch', { request });
};
const text = async (response: Response | undefined) => response && (await response.text());

describe('the service worker', () => {
	it('keeps the page, the small files and what the page loads first when it installs', async () => {
		site = {
			[PAGE]: () => new Response(`<link rel="modulepreload" href="${CHUNK}">`),
			[`${BASE}/favicon.svg`]: () => new Response('owl'),
			[CHUNK]: () => new Response('one')
		};
		await fire('install');
		expect(device.paths(NOW)).toEqual([PAGE, `${BASE}/favicon.svg`, CHUNK]);
	});

	it('does not install where the page itself does not come', async () => {
		site = { [PAGE]: () => new Response('', { status: 503 }) };
		await expect(fire('install')).rejects.toThrow('503');
	});

	it('removes the files of other versions as it takes over, and nothing else', async () => {
		await device.open(`${CACHE_PREFIX}v1`);
		await device.open(NOW);
		await device.open('of-another-app');
		await keepShare(ID, [new File(['x'], 'eins.pdf')]);
		await device.open(DEVICE_CACHE);

		await fire('activate');

		expect(await device.keys()).toEqual([NOW, 'of-another-app', SHARED_CACHE, DEVICE_CACHE]);
		expect(device.paths(SHARED_CACHE)).toEqual([sharedKey(BASE, ID, 0)]);
	});

	it('removes shares past their hour as it takes over', async () => {
		fixedDate('2026-03-02T10:00:00Z');
		await keepShare(ID, [new File(['x'], 'eins.pdf')]);
		vi.setSystemTime(Date.now() + SHARED_FOR_MS + 1);
		await fire('activate');
		expect(device.paths(SHARED_CACHE)).toEqual([]);
	});

	it('answers a file of the app from the device, and keeps one it had to fetch', async () => {
		site = { [CHUNK]: () => new Response('one') };
		expect(await text(await ask(CHUNK))).toBe('one');
		expect(await text(await ask(CHUNK))).toBe('one');
		expect(network).toHaveBeenCalledTimes(1);
	});

	it('keeps no refusal in place of a file', async () => {
		expect((await ask(CHUNK))?.status).toBe(404);
		expect(device.paths(NOW)).toEqual([]);
		site = { [CHUNK]: () => new Response('one') };
		expect(await text(await ask(CHUNK))).toBe('one');
	});

	it('hands a file on that the device has no room for', async () => {
		site = { [CHUNK]: () => new Response('one') };
		device.room = 0;
		expect(await text(await ask(CHUNK))).toBe('one');
		expect(device.paths(NOW)).toEqual([]);
	});

	it('leaves the API to the network', async () => {
		expect(await ask('/api/v1/documents')).toBeUndefined();
		expect(network).not.toHaveBeenCalled();
	});

	describe('asked for a page', () => {
		const LISTS = `${BASE}/documents`;
		const kept = async () => (await device.open(NOW)).put(PAGE, new Response('kept'));

		it('passes on what Lekto answers, its own failure too', async () => {
			await kept();
			site = { [LISTS]: () => new Response('fresh') };
			expect(await text(await ask(LISTS, 'navigate'))).toBe('fresh');
			site = { [LISTS]: () => Response.json({ title: 'broken' }, { status: 500 }) };
			expect((await ask(LISTS, 'navigate'))?.status).toBe(500);
		});

		it('starts the app from the device without a connection', async () => {
			await kept();
			network.mockRejectedValue(new TypeError('Failed to fetch'));
			expect(await text(await ask(LISTS, 'navigate'))).toBe('kept');
		});

		it('starts it from the device where a proxy answers for a Lekto that is not there', async () => {
			await kept();
			for (const [status, type] of [
				[502, 'text/html'],
				[503, 'application/json'],
				[500, 'text/plain']
			] as const) {
				site = {
					[LISTS]: () => new Response('proxy', { status, headers: { 'content-type': type } })
				};
				expect(await text(await ask(LISTS, 'navigate')), String(status)).toBe('kept');
			}
		});

		it('passes the failure on where the device holds no page', async () => {
			network.mockRejectedValue(new TypeError('Failed to fetch'));
			await expect(ask(LISTS, 'navigate')).rejects.toThrow();
			network.mockResolvedValue(new Response('proxy', { status: 502 }));
			expect((await ask(LISTS, 'navigate'))?.status).toBe(502);
		});
	});

	describe('given files by another app', () => {
		/** Post `files` to the share target; the address the answer leads to. */
		async function share(files: File[]) {
			const answer = await fire('fetch', {
				request: {
					url: new URL(sharePath(BASE), location.origin).href,
					method: 'POST',
					mode: 'navigate',
					formData: async () => ({ getAll: (name: string) => (name === 'files' ? files : []) })
				}
			});
			expect(answer?.status).toBe(303);
			return new URL(answer!.headers.get('location')!);
		}
		const pdf = (name: string) => new File([name], name, { type: 'application/pdf' });

		it('keeps them and leads to their page', async () => {
			const to = await share([pdf('eins.pdf'), pdf('zwei.pdf')]);
			const id = to.searchParams.get('id')!;
			expect(to.pathname).toBe(sharePath(BASE));
			expect([...to.searchParams.keys()]).toEqual(['id']);
			expect(device.paths(SHARED_CACHE)).toEqual([0, 1].map((index) => sharedKey(BASE, id, index)));
		});

		it('names how many did not fit', async () => {
			const files = Array.from({ length: SHARED_MAX_FILES + 2 }, (_, index) => pdf(`${index}.pdf`));
			expect((await share(files)).searchParams.get('left')).toBe('2');
		});

		it('keeps none and says so where the device has no room for all of them', async () => {
			device.room = 1;
			const to = await share([pdf('eins.pdf'), pdf('zwei.pdf')]);
			expect(to.pathname + to.search).toBe(unkeptAddress(BASE));
			expect(isUnkept(to.searchParams)).toBe(true);
			expect(device.paths(SHARED_CACHE)).toEqual([]);
		});

		it('makes room with what is past its hour', async () => {
			fixedDate('2026-03-02T10:00:00Z');
			await keepShare(ID, [pdf('eins.pdf')]);
			vi.setSystemTime(Date.now() + SHARED_FOR_MS + 1);
			device.room = 0;
			const to = await share([pdf('zwei.pdf')]);
			expect(isUnkept(to.searchParams)).toBe(false);
			expect(device.paths(SHARED_CACHE)).toEqual([sharedKey(BASE, to.searchParams.get('id')!, 0)]);
		});

		it('lets an older share go for a new one beyond the limits', async () => {
			await keepShare(ID, [pdf('eins.pdf')]);
			await share(Array.from({ length: SHARED_MAX_FILES }, (_, index) => pdf(`${index}.pdf`)));
			expect(device.paths(SHARED_CACHE)).toHaveLength(SHARED_MAX_FILES);
			expect(device.paths(SHARED_CACHE)).not.toContain(sharedKey(BASE, ID, 0));
		});
	});

	describe('told that the browser changed the subscription of this device', () => {
		const NOTE = {
			user: 'u1',
			endpoint: 'https://push.example/yesterday',
			name: 'Android · Chrome',
			locale: 'de'
		} as const;
		const renewed = subscriptionAt('https://push.example/renewed');
		let sent: Sent[];
		let tokens: (string | null)[];

		/** Lekto with `user` signed in, and what the browser's push service says to the worker. */
		function lekto(user: string | null, routes: Routes = {}) {
			[sent, tokens] = [[], []];
			const all: Routes = {
				'GET /api/v1/auth/me': () => (user ? meOf({ user: { id: user } }) : problem(401)),
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'BAUG' }),
				'GET /api/v1/push/devices': () => [pushDeviceOf('d-own', NOTE.endpoint)],
				'POST /api/v1/push/devices': (request) => {
					tokens.push(request.headers.get(CSRF_HEADER));
					return pushDeviceOf('d-new', renewed.endpoint);
				},
				'DELETE /api/v1/push/devices/d-own': () => noContent(),
				...routes
			};
			vi.stubGlobal('fetch', fakeApi(recording(all, sent)));
		}
		const pushManager = {
			getSubscription: vi.fn(async () => null),
			subscribe: vi.fn<(options: PushSubscriptionOptionsInit) => Promise<typeof renewed>>()
		};
		const changes = () => sent.filter(({ method }) => method !== 'GET');

		beforeEach(async () => {
			pushManager.subscribe.mockReset().mockResolvedValue(renewed);
			Object.assign(worker, { registration: { pushManager } });
			await noteDevice(NOTE);
		});

		it('enters the new address in place of the old one', async () => {
			lekto('u1');
			await fire('pushsubscriptionchange', { newSubscription: renewed });
			expect(changes().map(({ method, path }) => `${method} ${path}`)).toEqual([
				'DELETE /api/v1/push/devices/d-own',
				'POST /api/v1/push/devices'
			]);
			expect(sent.at(-1)!.body).toMatchObject({
				endpoint: renewed.endpoint,
				name: 'Android · Chrome',
				locale: 'de'
			});
			// The API takes a change only with the session's token.
			expect(tokens).toEqual([meOf().csrf_token]);
			expect(await ownDevice()).toEqual({ ...NOTE, endpoint: renewed.endpoint });
			expect(pushManager.subscribe).not.toHaveBeenCalled();
		});

		it('subscribes anew with the server’s key where the browser brings no subscription', async () => {
			lekto('u1');
			await fire('pushsubscriptionchange');
			expect(pushManager.subscribe).toHaveBeenCalledWith({
				userVisibleOnly: true,
				applicationServerKey: keyBytes('BAUG')
			});
			expect((await ownDevice())?.endpoint).toBe(renewed.endpoint);
		});

		it('leaves it to the app where nobody or someone else is signed in', async () => {
			for (const user of [null, 'u2']) {
				lekto(user);
				await fire('pushsubscriptionchange', { newSubscription: renewed });
				expect(changes(), String(user)).toEqual([]);
				expect(await ownDevice()).toEqual(NOTE);
			}
		});

		it('leaves it to the app where Lekto does not answer', async () => {
			lekto('u1', { 'POST /api/v1/push/devices': () => problem(500) });
			await fire('pushsubscriptionchange', { newSubscription: renewed });
			expect(await ownDevice()).toEqual(NOTE);
		});

		it('does nothing on a device that is switched off', async () => {
			await noteDevice(null);
			lekto('u1');
			await fire('pushsubscriptionchange', { newSubscription: renewed });
			expect(sent).toEqual([]);
		});
	});
});
