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
