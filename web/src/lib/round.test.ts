import { describe, expect, it, vi } from 'vitest';
import { Round } from './round.ts';

describe('Round', () => {
	/** A request that answers with how many of it there were. */
	const counting = () => {
		let asked = 0;
		return vi.fn(async () => ++asked);
	};

	it('asks once for the same, on its way or answered', async () => {
		const round = new Round();
		const ask = counting();
		const [first, second] = [
			round.once(['count', { tag: 't1' }], ask),
			round.once(['count', { tag: 't1' }], ask)
		];
		expect(await first).toBe(1);
		expect(await second).toBe(1);
		expect(await round.once(['count', { tag: 't1' }], ask)).toBe(1);
		expect(ask).toHaveBeenCalledTimes(1);
	});

	it('asks for what differs, a query without a value being the same as one without its key', async () => {
		const round = new Round();
		const ask = counting();
		await round.once(['count', {}], ask);
		await round.once(['count', { tag: undefined }], ask);
		expect(ask).toHaveBeenCalledTimes(1);
		await round.once(['count', { tag: 't1' }], ask);
		await round.once(['facets', {}], ask);
		expect(ask).toHaveBeenCalledTimes(3);
	});

	it('asks for everything anew in a new round, also for what is still on its way', async () => {
		const round = new Round();
		const ask = counting();
		const before = round.once('count', ask);
		round.begin();
		expect(await round.once('count', ask)).toBe(2);
		expect(await before).toBe(1);
	});

	it('tries again after a failure, which everyone who asked meanwhile gets', async () => {
		const round = new Round();
		const ask = vi.fn().mockRejectedValueOnce(new Error('down')).mockResolvedValue(3);
		const asked = [round.once('count', ask), round.once('count', ask)];
		expect(await Promise.allSettled(asked)).toMatchObject([
			{ status: 'rejected' },
			{ status: 'rejected' }
		]);
		expect(await round.once('count', ask)).toBe(3);
		expect(ask).toHaveBeenCalledTimes(2);
	});

	it('leaves the new round alone when a request of the one before fails', async () => {
		const round = new Round();
		let fail = () => {};
		const before = round.once(
			'count',
			() => new Promise((_, reject) => (fail = () => reject(new Error('down'))))
		);
		round.begin();
		const ask = counting();
		await round.once('count', ask);
		fail();
		await expect(before).rejects.toThrow('down');
		expect(await round.once('count', ask)).toBe(1);
	});
});
