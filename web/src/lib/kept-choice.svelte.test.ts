import { describe, expect, it, vi } from 'vitest';
import { KeptChoice } from './kept-choice.svelte.ts';

/** A choice whose saving is answered by hand, the nth press by `kept(n)` or `refused(n)`. */
function choice(first = 'a') {
	const waiting: { asked: string; keep(as?: string): void; refuse(): void }[] = [];
	const save = vi.fn(
		(asked: string) =>
			new Promise<string>((resolve, reject) => {
				waiting.push({
					asked,
					keep: (as = asked) => resolve(as),
					refuse: () => reject(new Error('refused'))
				});
			})
	);
	return { choice: new KeptChoice(first, save), waiting };
}

describe('KeptChoice', () => {
	it('follows a press at once, and stands as the server has it once it has answered', async () => {
		const { choice: kept, waiting } = choice();
		expect(kept.current).toBe('a');
		const saving = kept.choose('b');
		expect(kept.current).toBe('b');
		expect(waiting[0].asked).toBe('b');
		waiting[0].keep('B');
		await saving;
		expect(kept.current).toBe('B');
	});

	it('goes back to what the server has when a press is refused, and says so', async () => {
		const { choice: kept, waiting } = choice();
		const saving = kept.choose('b');
		waiting[0].refuse();
		await expect(saving).rejects.toThrow('refused');
		expect(kept.current).toBe('a');
	});

	it.each([
		['the earlier one first', [0, 1]],
		['the later one first', [1, 0]]
	])('goes back past two refused presses, %s', async (_name, order) => {
		const { choice: kept, waiting } = choice();
		const presses = [kept.choose('b'), kept.choose('c')];
		for (const at of order) {
			waiting[at].refuse();
			await expect(presses[at]).rejects.toThrow();
		}
		// Never 'b', which no server ever had.
		expect(kept.current).toBe('a');
	});

	it('shows the last press until its own answer, whatever becomes of an earlier one', async () => {
		const { choice: kept, waiting } = choice();
		const presses = [kept.choose('b'), kept.choose('c'), kept.choose('d')];
		waiting[0].refuse();
		await expect(presses[0]).rejects.toThrow();
		expect(kept.current).toBe('d');
		waiting[1].keep();
		await presses[1];
		expect(kept.current).toBe('d');
		waiting[2].keep();
		await presses[2];
		expect(kept.current).toBe('d');
	});

	it('stands as the earlier press where only the later one is refused', async () => {
		const { choice: kept, waiting } = choice();
		const presses = [kept.choose('b'), kept.choose('c')];
		waiting[1].refuse();
		await expect(presses[1]).rejects.toThrow();
		expect(kept.current).toBe('a');
		waiting[0].keep();
		await presses[0];
		expect(kept.current).toBe('b');
	});

	it('keeps the last press when the answer to an earlier one comes late', async () => {
		const { choice: kept, waiting } = choice();
		const presses = [kept.choose('b'), kept.choose('c')];
		waiting[1].keep();
		await presses[1];
		waiting[0].keep();
		await presses[0];
		expect(kept.current).toBe('c');
	});

	it('stays as the later press was kept when an earlier one is refused late', async () => {
		const { choice: kept, waiting } = choice();
		const presses = [kept.choose('b'), kept.choose('c')];
		waiting[1].keep();
		await presses[1];
		waiting[0].refuse();
		await expect(presses[0]).rejects.toThrow();
		expect(kept.current).toBe('c');
	});

	it('takes what was read, but not where it may be older than a press', async () => {
		const { choice: kept, waiting } = choice();
		kept.reading()('b');
		expect(kept.current).toBe('b');

		// Asked before the press, answered while it waits and after it was kept.
		const [first, second] = [kept.reading(), kept.reading()];
		const saving = kept.choose('c');
		// Asked while the press waits.
		const third = kept.reading();
		first('b');
		expect(kept.current).toBe('c');
		waiting[0].keep();
		await saving;
		second('b');
		third('b');
		expect(kept.current).toBe('c');

		kept.reading()('d');
		expect(kept.current).toBe('d');
	});
});
