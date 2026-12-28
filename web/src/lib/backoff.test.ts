import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
	forgetRetries,
	nextRetry,
	RETRY_FIRST_MS,
	RETRY_MAX_MS,
	retryDelay
} from '#lib/backoff.ts';

describe('retryDelay', () => {
	it('doubles the wait up to a minute', () => {
		const middle = () => 0.5;
		expect([1, 2, 3, 4, 5, 6, 20].map((failures) => retryDelay(failures, middle))).toEqual([
			5_000, 10_000, 20_000, 40_000, 60_000, 60_000, 60_000
		]);
	});

	it('spreads the wait by a fifth either way', () => {
		expect(retryDelay(1, () => 0)).toBe(RETRY_FIRST_MS * 0.8);
		expect(retryDelay(1, () => 1)).toBe(RETRY_FIRST_MS * 1.2);
		expect(retryDelay(9, () => 1)).toBe(RETRY_MAX_MS * 1.2);
	});
});

describe('nextRetry', () => {
	const middle = () => 0.5;
	beforeEach(forgetRetries);

	it('waits longer each time a server that cannot be reached is asked again', () => {
		let now = 1_000_000;
		const waits = [1, 2, 3, 4, 5, 6].map(() => {
			const wait = nextRetry(now, middle);
			now += wait;
			return wait;
		});
		expect(waits).toEqual([5_000, 10_000, 20_000, 40_000, 60_000, 60_000]);
	});

	it('lets the cards of a page that failed together ask together, counting once', () => {
		expect(nextRetry(1_000_000, middle)).toBe(5_000);
		expect(nextRetry(1_000_000, middle)).toBe(5_000);
		expect(nextRetry(1_000_300, middle)).toBe(4_700);
		// The moment: whoever asks first (a timer may come a little early) starts the next wait.
		expect(nextRetry(1_004_999, middle)).toBe(10_000);
		expect(nextRetry(1_005_010, middle)).toBe(9_989);
	});

	it('counts for the whole tab, over a reload too, and starts over after a quiet while', () => {
		expect(nextRetry(1_000_000, middle)).toBe(5_000);
		// The page loaded again: the same count.
		expect(JSON.parse(sessionStorage.getItem('lekto.retry') ?? '{}').failures).toBe(1);
		expect(nextRetry(1_005_000, middle)).toBe(10_000);
		// Not yet: nothing asked for a minute and a half only.
		const still = 1_005_000 + 1.5 * RETRY_MAX_MS;
		expect(nextRetry(still, middle)).toBe(20_000);
		// The server was back for a while.
		expect(nextRetry(still + 2 * RETRY_MAX_MS + 1, middle)).toBe(5_000);
	});

	it('waits no longer than the longest wait where the clock was set back meanwhile', () => {
		const longest = RETRY_MAX_MS * 1.2;
		const left = { failures: 9, at: 1_000_000, until: 1_000_000 + longest };
		sessionStorage.setItem('lekto.retry', JSON.stringify(left));
		expect(nextRetry(1_000_000, middle)).toBe(longest);
		expect(nextRetry(1_000_000 - 3_600_000, middle)).toBe(RETRY_MAX_MS);
	});

	it('goes on with the count the page before a reload left, not with half a one', () => {
		const left = { failures: 2, at: 1_000_000, until: 1_010_000 };
		sessionStorage.setItem('lekto.retry', JSON.stringify(left));
		expect(nextRetry(1_010_000, middle)).toBe(20_000);
		forgetRetries();
		sessionStorage.setItem('lekto.retry', JSON.stringify({ failures: 2 }));
		expect(nextRetry(1_010_000, middle)).toBe(5_000);
	});

	it('counts in the page where the browser keeps nothing', () => {
		const blocked = () => {
			throw new DOMException('denied', 'SecurityError');
		};
		vi.spyOn(Storage.prototype, 'getItem').mockImplementation(blocked);
		vi.spyOn(Storage.prototype, 'setItem').mockImplementation(blocked);
		expect(nextRetry(1_000_000, middle)).toBe(5_000);
		expect(nextRetry(1_005_000, middle)).toBe(10_000);
	});
});
