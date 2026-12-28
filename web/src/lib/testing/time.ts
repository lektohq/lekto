/**
 * Time in tests without waiting a fixed while: what a component does after a delay is brought
 * about with fake timers (`fakeTime`, `elapse`, `elapseUntil`); what follows an answer is waited
 * for until the answers settled (`settled`). What day it is, here and in the browser, is held by
 * `fixedDate`.
 */

import { expect, onTestFinished, vi, type Mock } from 'vitest';

/** How long every wait of a test takes at most: `waitFor` and `findBy…` (`tests/setup.ts`) and
 * `elapseUntil`. A busy machine needs more than their second. */
export const PATIENCE_MS = 10_000;

/** Fake timers for this test, `Date` and `performance` with them, so that what measures time
 * sees it pass; real again when the test ends. Once faked, `@testing-library`'s `waitFor` and
 * `findBy…` wait on the fake clock, which stands: wait with `elapseUntil`, and set `userEvent`
 * up with `advanceTimers: vi.advanceTimersByTime`. */
export function fakeTime(): void {
	vi.useFakeTimers({
		toFake: [
			'setTimeout',
			'clearTimeout',
			'setInterval',
			'clearInterval',
			'requestAnimationFrame',
			'cancelAnimationFrame',
			'Date',
			'performance'
		]
	});
	onTestFinished(() => {
		vi.useRealTimers();
	});
}

/** The moment it is in this test, until it ends, with the timers left real; in the zone `zone`
 * of the browser, if given. A browser on Kiritimati (`FAR_EAST`) is a day ahead of the server
 * (`Europe/Berlin`, `tests/setup.ts`) for more than half of the day. */
export function fixedDate(now: string | Date, zone?: string): void {
	if (zone) vi.stubEnv('TZ', zone);
	vi.useFakeTimers({ now: new Date(now), toFake: ['Date'] });
	onTestFinished(() => {
		vi.useRealTimers();
	});
}

/** The first zone a new day reaches, 14 hours ahead of UTC. */
export const FAR_EAST = 'Pacific/Kiritimati';

/** Let `ms` pass on the fake clock: what falls due runs, and the promises it starts. */
export async function elapse(ms: number): Promise<void> {
	await vi.advanceTimersByTimeAsync(ms);
}

/** Wait until `check` passes, and give what it gives, while the fake clock goes on by 50 ms from
 * one look to the next. With the real clock too, for a helper that serves tests of both; a test
 * with the real clock takes `waitFor` of `@testing-library/svelte`. */
export function elapseUntil<T>(check: () => T | Promise<T>): Promise<T> {
	return vi.waitFor(check, { timeout: PATIENCE_MS });
}

/** Every call of `mock` (the faked fetch, unless another is named) has its answer, and what the
 * answers started ran: their promise chains and Svelte's updates, one turn of the event loop
 * after the last. For a check that a late answer, or none, changes nothing; real timers only. */
export async function settled(mock?: Mock): Promise<void> {
	const fake = mock ?? globalThis.fetch;
	if (vi.isMockFunction(fake)) {
		await elapseUntil(() =>
			expect(fake.mock.settledResults.some((result) => result.type === 'incomplete')).toBe(false)
		);
	}
	await turn();
}

/** One turn of the event loop: what is already due ran. Where answers are still held on
 * purpose; else `settled`. Real timers only. */
export async function turn(): Promise<void> {
	await new Promise((resolve) => setTimeout(resolve, 0));
}
