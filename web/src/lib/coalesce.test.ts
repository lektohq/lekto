import { beforeEach, describe, expect, it, vi } from 'vitest';
import { coalesced } from './coalesce.ts';

beforeEach(() => vi.useFakeTimers());

describe('coalesced', () => {
	it('runs once after a burst, and not at all when cancelled', () => {
		const run = vi.fn();
		const later = coalesced(run, 300);
		later();
		vi.advanceTimersByTime(200);
		later();
		later();
		vi.advanceTimersByTime(299);
		expect(run).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(run).toHaveBeenCalledOnce();
		later();
		later.cancel();
		vi.advanceTimersByTime(10_000);
		expect(run).toHaveBeenCalledOnce();
	});

	it('runs every three seconds while calls come without a pause, and after the last', () => {
		const began = Date.now();
		const ran: number[] = [];
		const later = coalesced(() => ran.push(Date.now() - began), 300);
		for (let at = 0; at < 7000; at += 200) {
			later();
			vi.advanceTimersByTime(200);
		}
		vi.advanceTimersByTime(10_000);
		expect(ran).toEqual([3000, 6000, 7100]);
	});

	it('waits as long as it is told at each call', () => {
		const run = vi.fn();
		let wait = 300;
		const later = coalesced(run, () => wait);
		later();
		wait = 1000;
		later();
		vi.advanceTimersByTime(999);
		expect(run).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(run).toHaveBeenCalledOnce();
	});

	it('counts the three seconds from the first call of each burst', () => {
		const began = Date.now();
		const ran: number[] = [];
		const later = coalesced(() => ran.push(Date.now() - began), 300);
		later(); // runs at 300
		vi.advanceTimersByTime(2900);
		later();
		vi.advanceTimersByTime(10_000);
		expect(ran).toEqual([300, 3200]);
	});

	it('runs a call still waiting at once when flushed, and only then', () => {
		const run = vi.fn();
		const later = coalesced(run, 300);
		later.flush();
		expect(run).not.toHaveBeenCalled();
		later();
		later.flush();
		expect(run).toHaveBeenCalledOnce();
		vi.advanceTimersByTime(10_000);
		later.flush();
		expect(run).toHaveBeenCalledOnce();
	});
});
