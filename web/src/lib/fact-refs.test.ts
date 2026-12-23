import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRefs, refOf, refValue } from '#lib/fact-refs.svelte.ts';
import { knowRef } from '#lib/testing/refs.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';

beforeEach(forgetRefs);
afterEach(() => vi.useRealTimers());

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
		vi.useFakeTimers();
		expect(refValue('iban', 'r1')).toBeUndefined();
		await vi.advanceTimersByTimeAsync(0);
		online = true;
		await vi.advanceTimersByTimeAsync(6_000); // the first wait, at its longest
		expect(refValue('iban', 'r1')).toBeUndefined(); // asked again: the first never arrived
		vi.useRealTimers();
		await vi.waitFor(() => expect(refValue('iban', 'r1')).toBe('DE89 3704 0044 0532 0130 00'));
		expect(api).toHaveBeenCalledTimes(2);
	});

	it('does not ask again after a refusal', async () => {
		const api = fakeApi({ 'GET /api/v1/identifiers/refs/iban/r9': () => problem(404) });
		vi.stubGlobal('fetch', api);
		expect(refValue('iban', 'r9')).toBeUndefined();
		await vi.waitFor(() => expect(refValue('iban', 'r9')).toBeNull());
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
		await knowRef('iban', 'r1', 'DE89 3704 0044 0532 0130 00');
		expect(refValue('iban', 'r1')).toBe('DE89 3704 0044 0532 0130 00');
		expect(refValue('iban', 'r2')).toBeUndefined(); // asks
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		forgetRefs();
		expect(refValue('iban', 'r1')).toBeUndefined();
		answer({ kind: 'iban', ref: 'r2', value: 'DE02 1203 0000 0000 2020 51' });
		await new Promise((resolve) => setTimeout(resolve, 0));
		// The answer was for the person before: it is not kept (and r2 is asked again).
		expect(refValue('iban', 'r2')).toBeUndefined();
	});

	it('does not keep a value made for the person before', async () => {
		let answer: (value: unknown) => void = () => {};
		const api = fakeApi(
			{ 'POST /api/v1/identifiers/refs': () => new Promise((resolve) => (answer = resolve)) },
			() => new Promise<Response>(() => {})
		);
		vi.stubGlobal('fetch', api);
		const made = refOf('iban', 'DE89 3704 0044 0532 0130 00');
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		forgetRefs();
		answer({ kind: 'iban', ref: 'r1', value: 'DE89370400440532013000' });
		expect(await made).toBe('r1');
		expect(refValue('iban', 'r1')).toBeUndefined();
	});
});
