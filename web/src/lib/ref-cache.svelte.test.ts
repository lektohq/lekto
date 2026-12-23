import { flushSync } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import { refCache } from '#lib/ref-cache.svelte.ts';
import { problemOf } from '#lib/testing/api.ts';

const refused = (status: number) => new ApiError(status, problemOf(status), null);
const gateway = () => new ApiError(502, null, null);
const offline = () => new TypeError('Failed to fetch');

/** An answer the test gives when it likes. */
function later<T>() {
	let resolve: (value: T) => void = () => {};
	let reject: (error: unknown) => void = () => {};
	const promise = new Promise<T>((yes, no) => {
		resolve = yes;
		reject = no;
	});
	return { promise, resolve, reject };
}

const settle = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
	vi.useFakeTimers();
	// The waits without their spread: 5 s, then 10 s.
	vi.spyOn(Math, 'random').mockReturnValue(0.5);
});
afterEach(() => vi.useRealTimers());

describe('the cache behind references', () => {
	it('asks once and keeps the answer', async () => {
		const fetch = vi.fn(async () => 'a value');
		const cache = refCache(fetch);
		expect(cache.of('r')).toBeUndefined();
		expect(cache.of('r')).toBeUndefined();
		await settle();
		expect(cache.of('r')).toBe('a value');
		expect(fetch).toHaveBeenCalledTimes(1);
	});

	it.each([403, 404, 422])('keeps a refusal with %i and never asks again', async (status) => {
		const fetch = vi.fn<() => Promise<string>>().mockRejectedValue(refused(status));
		const cache = refCache(fetch);
		cache.of('r');
		await settle();
		expect(cache.of('r')).toBeNull();
		await vi.advanceTimersByTimeAsync(3_600_000);
		expect(cache.of('r')).toBeNull();
		expect(fetch).toHaveBeenCalledTimes(1);
	});

	it.each([
		['no answer', offline()],
		['a 502 of a proxy', gateway()],
		['a 503 of the API', refused(503)]
	])('asks again after %s, once a wait is over, and longer each time', async (_, error) => {
		const fetch = vi.fn<() => Promise<string>>().mockRejectedValue(error);
		const cache = refCache(fetch);
		cache.of('r');
		for (const [wait, calls] of [
			[5_000, 1],
			[10_000, 2],
			[20_000, 3]
		]) {
			await settle();
			expect(cache.of('r')).toBeUndefined();
			expect(cache.of('r')).toBeUndefined();
			await vi.advanceTimersByTimeAsync(wait - 1);
			expect(cache.of('r')).toBeUndefined();
			expect(fetch).toHaveBeenCalledTimes(calls);
			await vi.advanceTimersByTimeAsync(1);
			cache.of('r');
			expect(fetch).toHaveBeenCalledTimes(calls + 1);
		}
	});

	it('has what still shows a reference ask again by itself after the wait', async () => {
		const first = later<string>();
		const fetch = vi.fn<() => Promise<string>>().mockReturnValueOnce(first.promise);
		fetch.mockResolvedValue('a value');
		const cache = refCache(fetch);
		const shown: (string | null | undefined)[] = [];
		const show = (at: number) =>
			$effect.root(() => {
				$effect(() => {
					shown[at] = cache.of('r');
				});
			});
		const asking = show(0);
		flushSync();
		// Shown only while the request is on its way, and on after the other one left.
		const joining = show(1);
		flushSync();
		asking();
		first.reject(gateway());
		await settle();
		flushSync();
		await vi.advanceTimersByTimeAsync(5_000);
		flushSync();
		await settle();
		flushSync();
		expect(shown[1]).toBe('a value');
		expect(fetch).toHaveBeenCalledTimes(2);
		joining();
	});

	it('drops what was on its way when all was forgotten, asked or learned', async () => {
		const asked = later<string>();
		const made = later<{ ref: string }>();
		const fetch = vi.fn<() => Promise<string>>().mockReturnValueOnce(asked.promise);
		fetch.mockReturnValue(new Promise(() => {}));
		const cache = refCache(fetch);
		await cache.learn(Promise.resolve('of the person before'), (value) => [['known', value]]);
		cache.of('asked');
		const learned = cache.learn(made.promise, (found) => [[found.ref, 'made before']]);
		cache.forget();
		asked.resolve('of the person before');
		made.resolve({ ref: 'made' });
		expect(await learned).toEqual({ ref: 'made' });
		await settle();
		for (const ref of ['known', 'asked', 'made']) expect(cache.of(ref)).toBeUndefined();
	});

	it('does not let a failure that comes after forgetting hold up the next person', async () => {
		const before = later<string>();
		const fetch = vi.fn<() => Promise<string>>().mockReturnValueOnce(before.promise);
		fetch.mockResolvedValue('of the next person');
		const cache = refCache(fetch);
		cache.of('r');
		cache.forget();
		before.reject(refused(404));
		await settle();
		cache.of('r');
		await settle();
		expect(cache.of('r')).toBe('of the next person');
	});

	it('forgets its waits too', async () => {
		const fetch = vi.fn<() => Promise<string>>().mockRejectedValue(offline());
		const cache = refCache(fetch);
		cache.of('r');
		await settle();
		cache.forget();
		expect(vi.getTimerCount()).toBe(0);
		cache.of('r');
		expect(fetch).toHaveBeenCalledTimes(2);
	});

	it('keeps what another answer told over a refusal that comes later', async () => {
		const asked = later<string>();
		const cache = refCache(() => asked.promise);
		cache.of('r');
		await cache.learn(Promise.resolve('a value'), (value) => [['r', value]]);
		asked.reject(refused(404));
		await settle();
		expect(cache.of('r')).toBe('a value');
	});
});
