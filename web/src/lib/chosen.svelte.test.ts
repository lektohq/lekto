import { flushSync } from 'svelte';
import { describe, expect, it } from 'vitest';
import { Chosen } from './chosen.svelte.ts';

describe('what is chosen for an action on many', () => {
	it('chooses one, a page, and lets go of what is gone, in the order chosen', () => {
		const chosen = new Chosen();
		chosen.turn('b', true);
		chosen.addAll(['a', 'b', 'c']);
		expect([...chosen]).toEqual(['b', 'a', 'c']);
		chosen.turn('a', false);
		expect([...chosen]).toEqual(['b', 'c']);
		chosen.keep(['c', 'd']);
		expect([...chosen]).toEqual(['c']);
		chosen.addAll(['d', 'e']);
		chosen.drop(['c', 'e', 'x']);
		expect([...chosen]).toEqual(['d']);
	});

	it.each([
		['one left, the next moved up', ['b', 'c', 'd', 'e'], true, ['b', 'c', 'd', 'z']],
		['the last left', ['a', 'b', 'c', 'e'], true, ['a', 'b', 'c', 'z']],
		[
			'a new one pushed the last off the page',
			['x', 'a', 'b', 'c'],
			true,
			['a', 'b', 'c', 'd', 'z']
		],
		['one left and two came', ['x', 'y', 'b', 'c'], true, ['b', 'c', 'd', 'z']],
		['all left', ['e', 'f'], true, ['z']],
		['the whole list is loaded', ['b', 'd'], false, ['b', 'd']]
	] as const)('follows a list that loads page by page: %s', (_, now, more, left) => {
		const chosen = new Chosen();
		// `z` was chosen on a page that is not loaded any more.
		chosen.addAll(['a', 'b', 'c', 'd', 'z']);
		chosen.follow(['a', 'b', 'c', 'd'], now, more);
		expect([...chosen]).toEqual(left);
	});

	it('tells what shows it, for an id not chosen yet too', () => {
		const chosen = new Chosen();
		const seen: boolean[] = [];
		const end = $effect.root(() => {
			$effect(() => {
				seen.push(chosen.has('a'));
			});
		});
		flushSync();
		chosen.turn('a', true);
		flushSync();
		chosen.clear();
		flushSync();
		end();
		expect(seen).toEqual([false, true, false]);
	});
});
