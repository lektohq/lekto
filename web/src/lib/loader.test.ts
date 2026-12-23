import { describe, expect, it } from 'vitest';
import { loader } from './loader.svelte.ts';

/** A loader whose requests are answered by hand, in any order. */
function byHand() {
	const requests: { resolve: (found: string) => void; reject: (why: Error) => void }[] = [];
	const taken: string[] = [];
	const list = loader(
		() => new Promise<string>((resolve, reject) => requests.push({ resolve, reject })),
		(found) => taken.push(found)
	);
	return { requests, taken, list };
}

describe('loader', () => {
	it('takes the answer of the newest request only, whichever comes last', async () => {
		const { requests, taken, list } = byHand();
		const loads = [list.load(), list.load()];
		requests[1].resolve('new');
		requests[0].resolve('old');
		await Promise.all(loads);
		expect(taken).toEqual(['new']);
	});

	it('says why the newest failed, until one succeeds', async () => {
		const { requests, taken, list } = byHand();
		let loads = [list.load(), list.load()];
		requests[0].reject(new Error('overtaken'));
		await loads[0];
		expect(list.problem).toBeNull();
		requests[1].reject(new Error('gone'));
		await loads[1];
		expect(list.problem).not.toBeNull();
		loads = [list.load()];
		// The words stay until there is an answer.
		expect(list.problem).not.toBeNull();
		requests[2].resolve('there');
		await loads[0];
		expect(list.problem).toBeNull();
		expect(taken).toEqual(['there']);
	});
});
