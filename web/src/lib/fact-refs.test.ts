import { beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRefs, refValue, rememberRef } from '#lib/fact-refs.svelte.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';

beforeEach(forgetRefs);

describe('the values behind references', () => {
	it('asks again after no answer came', async () => {
		let online = false;
		const api = fakeApi({
			'GET /api/v1/identifiers/refs/iban/r1': () => {
				if (!online) throw new TypeError('Failed to fetch');
				return { kind: 'iban', ref: 'r1', value: 'DE89 3704 0044 0532 0130 00' };
			}
		});
		vi.stubGlobal('fetch', api);
		expect(refValue('iban', 'r1')).toBeNull();
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		await new Promise((resolve) => setTimeout(resolve, 0));
		online = true;
		expect(refValue('iban', 'r1')).toBeNull(); // asked again: the first never arrived
		await vi.waitFor(() => expect(refValue('iban', 'r1')).toBe('DE89 3704 0044 0532 0130 00'));
		expect(api).toHaveBeenCalledTimes(2);
	});

	it('does not ask again after a refusal', async () => {
		const api = fakeApi({ 'GET /api/v1/identifiers/refs/iban/r9': () => problem(404) });
		vi.stubGlobal('fetch', api);
		expect(refValue('iban', 'r9')).toBeNull();
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		await new Promise((resolve) => setTimeout(resolve, 0));
		expect(refValue('iban', 'r9')).toBeNull(); // not asked again: the refusal stays
		await new Promise((resolve) => setTimeout(resolve, 0));
		expect(api).toHaveBeenCalledTimes(1);
	});

	it('forgets every value, and drops an answer that comes after', async () => {
		let answer: (value: unknown) => void = () => {};
		const api = fakeApi(
			{
				'GET /api/v1/identifiers/refs/iban/r2': () => new Promise((resolve) => (answer = resolve))
			},
			() => new Promise<Response>(() => {})
		);
		vi.stubGlobal('fetch', api);
		rememberRef('iban', 'r1', 'DE89 3704 0044 0532 0130 00');
		expect(refValue('iban', 'r1')).toBe('DE89 3704 0044 0532 0130 00');
		expect(refValue('iban', 'r2')).toBeNull(); // asks
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		forgetRefs();
		expect(refValue('iban', 'r1')).toBeNull();
		answer({ kind: 'iban', ref: 'r2', value: 'DE02 1203 0000 0000 2020 51' });
		await new Promise((resolve) => setTimeout(resolve, 0));
		// The answer was for the person before: it is not kept (and r2 is asked again).
		expect(refValue('iban', 'r2')).toBeNull();
	});
});
