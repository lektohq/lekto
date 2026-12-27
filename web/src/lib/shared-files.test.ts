import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ownerKey, SHARED_CACHE, SHARED_FOR_MS, sharedKey, SHARE_HEADERS } from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import {
	forgetAllShared,
	forgetShared,
	forgetSharedFile,
	keepShare,
	readShares,
	tendShares,
	waitingShares
} from '#lib/shared-files.ts';
import { fakeCaches, type FakeCaches } from '#lib/testing/caches.ts';
import { fixedDate } from '#lib/testing/time.ts';

const FIRST = '0b0e7c1e-2f2a-4d67-9a43-6f1f0c2d9e11';
const SECOND = '1c1f8d2f-3a3b-4e78-8b54-7a2a1d3e0f22';
const NOW = Date.parse('2026-03-02T10:00:00Z');
const pdf = (name: string) => new File([name], name, { type: 'application/pdf' });

describe('the files shared with the app', () => {
	let device: FakeCaches;

	beforeEach(() => {
		device = fakeCaches();
		fixedDate(new Date(NOW));
	});

	/** Share `names` as `id`, `ago` before now. */
	async function share(id: string, names: string[], ago = 0) {
		vi.setSystemTime(NOW - ago);
		await keepShare(id, names.map(pdf));
		vi.setSystemTime(NOW);
	}
	const read = async (user = 'u1') =>
		(await readShares(user)).map(({ id, files }) => [id, files.map((file) => file.name)]);

	it('are read share by share, the newest first, each in its order, with names and kinds', async () => {
		const names = Array.from({ length: 11 }, (_, index) => `${index}.pdf`);
		await share(FIRST, names, 60_000);
		await share(SECOND, ['Größe 3 ä.pdf']);

		expect(await read()).toEqual([
			[SECOND, ['Größe 3 ä.pdf']],
			[FIRST, names]
		]);
		const [{ files, kept }] = await readShares('u1');
		expect(kept).toBe(NOW);
		expect(files[0].type).toBe('application/pdf');
		expect(await files[0].text()).toBe('Größe 3 ä.pdf');
	});

	it('stay on the device when read: a share opened again is still there', async () => {
		await share(FIRST, ['eins.pdf']);
		await read();
		expect(await read()).toEqual([[FIRST, ['eins.pdf']]]);
	});

	it('come without one that is gone meanwhile, a name the device lost said as "file"', async () => {
		await share(FIRST, ['eins.pdf', 'zwei.pdf', 'drei.pdf']);
		const cache = await caches.open(SHARED_CACHE);
		const match = cache.match.bind(cache);
		const looks = new Map<string, number>();
		vi.spyOn(cache, 'match').mockImplementation(async (request) => {
			const response = await match(request);
			const path = request instanceof Request ? request.url : String(request);
			const look = (looks.get(path) ?? 0) + 1;
			looks.set(path, look);
			// What is listed is looked at first; then the files are read.
			if (!response || look === 1) return response;
			if (path.endsWith('/0')) return undefined;
			if (!path.endsWith('/1')) return response;
			const headers = new Headers(response.headers);
			headers.delete(SHARE_HEADERS.name);
			return new Response(await response.blob(), { headers });
		});

		expect(await read()).toEqual([[FIRST, ['file', 'drei.pdf']]]);
	});

	it('leave the device one by one, each when its upload has a result', async () => {
		await share(FIRST, ['eins.pdf', 'zwei.pdf']);
		const [{ files }] = await readShares('u1');

		await forgetSharedFile(files[0]);
		// The other one, which failed perhaps, is still there to be tried again.
		expect(await read()).toEqual([[FIRST, ['zwei.pdf']]]);
		// A file that was not read from a share: nothing happens.
		await forgetSharedFile(pdf('other.pdf'));
		expect(await read()).toEqual([[FIRST, ['zwei.pdf']]]);

		await forgetSharedFile(files[1]);
		expect(await read()).toEqual([]);
		// Nothing of the share stays, not whose it was either.
		expect(device.paths(SHARED_CACHE)).toEqual([]);
	});

	it('leave the device when discarded, those of another share stay', async () => {
		await share(FIRST, ['eins.pdf', 'zwei.pdf']);
		await share(SECOND, ['drei.pdf']);
		await read();

		await forgetShared(FIRST);

		expect(await read()).toEqual([[SECOND, ['drei.pdf']]]);
		expect(device.paths(SHARED_CACHE)).toEqual([
			sharedKey(BASE, SECOND, 0),
			ownerKey(BASE, SECOND)
		]);
	});

	it('are handed out for an hour, and gone after it', async () => {
		await share(FIRST, ['alt.pdf'], SHARED_FOR_MS + 1);
		await share(SECOND, ['neu.pdf'], SHARED_FOR_MS);

		expect(await read()).toEqual([[SECOND, ['neu.pdf']]]);
		expect(device.paths(SHARED_CACHE)).not.toContain(sharedKey(BASE, FIRST, 0));
	});

	it('go after their hour also where nobody reads them', async () => {
		await share(FIRST, ['alt.pdf'], SHARED_FOR_MS + 1);
		await tendShares();
		expect(device.paths(SHARED_CACHE)).toEqual([]);
	});

	it('are of who was signed in when the app first saw them, and gone for anyone else', async () => {
		await share(FIRST, ['eins.pdf']);
		expect(await read('u1')).toEqual([[FIRST, ['eins.pdf']]]);
		// Nobody signed in (the sign-in page), then the same person again.
		await tendShares({ user: null });
		expect(await read('u1')).toEqual([[FIRST, ['eins.pdf']]]);

		expect(await read('u2')).toEqual([]);
		expect(device.paths(SHARED_CACHE)).toEqual([]);
	});

	it('are counted without being read', async () => {
		await share(FIRST, ['eins.pdf', 'zwei.pdf'], 60_000);
		await share(SECOND, ['drei.pdf']);
		const blob = vi.spyOn(Response.prototype, 'blob');

		const waiting = await waitingShares('u1');

		expect(waiting.map(({ id, files }) => [id, files])).toEqual([
			[SECOND, 1],
			[FIRST, 2]
		]);
		expect(blob).not.toHaveBeenCalled();
	});

	it('are read on a device without room to note whose they are', async () => {
		await share(FIRST, ['eins.pdf']);
		device.room = 0;
		expect(await read('u1')).toEqual([[FIRST, ['eins.pdf']]]);
		device.room = 1;
		await read('u1');
		expect(device.paths(SHARED_CACHE)).toContain(ownerKey(BASE, FIRST));
	});

	it('are no share where another window has them uploaded meanwhile', async () => {
		await share(FIRST, ['eins.pdf']);
		const cache = await device.open(SHARED_CACHE);
		const match = cache.match;
		vi.spyOn(cache, 'match').mockImplementationOnce(match).mockResolvedValue(undefined);
		expect(await read()).toEqual([]);
	});

	it('are kept all or not at all where the device has no room', async () => {
		await share(FIRST, ['eins.pdf']);
		device.room = 1;
		await expect(keepShare(SECOND, [pdf('zwei.pdf'), pdf('drei.pdf')])).rejects.toThrow('no room');
		expect(device.paths(SHARED_CACHE)).toEqual([sharedKey(BASE, FIRST, 0)]);
	});

	it('all go when the person signs out', async () => {
		await share(FIRST, ['eins.pdf']);
		await share(SECOND, ['zwei.pdf']);
		await forgetAllShared();
		expect(await read()).toEqual([]);
		expect(await device.keys()).toEqual([]);
	});

	it('leave no cache behind on a device nothing was shared with', async () => {
		expect(await read()).toEqual([]);
		await tendShares({ user: 'u1' });
		await forgetShared(FIRST);
		expect(await device.keys()).toEqual([]);
	});

	it('are none without the Cache API', async () => {
		vi.unstubAllGlobals();
		expect(await read()).toEqual([]);
		await expect(tendShares()).resolves.toBeUndefined();
		await expect(forgetShared(FIRST)).resolves.toBeUndefined();
		await expect(forgetAllShared()).resolves.toBeUndefined();
	});

	it('of an address that names no kept share are swept away', async () => {
		const cache = await device.open(SHARED_CACHE);
		await cache.put(
			`${BASE}/elsewhere`,
			new Response('x', { headers: { [SHARE_HEADERS.size]: '1' } })
		);
		expect(await read()).toEqual([]);
		expect(device.paths(SHARED_CACHE)).toEqual([]);
	});
});
