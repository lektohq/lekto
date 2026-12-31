import { describe, expect, it, vi } from 'vitest';
import { fakeApi, held, inTurn, json, masterData, problem } from '#lib/testing/api.ts';
import { PageLookup } from './lookup.svelte.ts';

const USERS = [{ id: 'u1', username: 'john', role: 'user', active: true }];

describe('the master data of a page', () => {
	it('keeps the newest answer, not the slowest', async () => {
		let releaseFirst = () => {};
		const first = new Promise<Response>((resolve) => {
			releaseFirst = () => resolve(json([]));
		});
		let asked = 0;
		vi.stubGlobal(
			'fetch',
			fakeApi({ ...masterData(), 'GET /api/v1/users': () => (++asked === 1 ? first : USERS) })
		);
		const lookup = new PageLookup();
		const slow = lookup.load();
		await lookup.load();
		expect(lookup.value?.users).toEqual(USERS);
		releaseFirst();
		await slow;
		expect(lookup.value?.users).toEqual(USERS);
	});

	it('says nothing of an older load that fails late', async () => {
		const first = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({ ...masterData(), 'GET /api/v1/users': inTurn(first.route, () => USERS) })
		);
		const onerror = vi.fn();
		const lookup = new PageLookup(onerror);
		const slow = lookup.load();
		await lookup.load();
		first.answer(problem(500));
		await slow;
		expect(lookup.problem).toBeNull();
		expect(onerror).not.toHaveBeenCalled();
	});

	it('tells a listener of a failure and clears it with the next load', async () => {
		const onerror = vi.fn();
		vi.stubGlobal(
			'fetch',
			fakeApi({ ...masterData(), 'GET /api/v1/users': () => problem(500, { detail: 'Down' }) })
		);
		const lookup = new PageLookup(onerror);
		await lookup.load();
		expect(lookup.value).toBeNull();
		expect(lookup.problem).toBeTruthy();
		expect(onerror).toHaveBeenCalledOnce();

		vi.stubGlobal('fetch', fakeApi(masterData()));
		await lookup.load();
		expect(lookup.problem).toBeNull();
		expect(lookup.value?.users).toEqual([]);
	});
});
