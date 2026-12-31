import { flushSync } from 'svelte';
import { expect, it, onTestFinished, vi } from 'vitest';
import { ScreenQuery } from './screen-query.svelte.ts';

it('says whether the window is as asked, now and as it changes', () => {
	const window = Object.assign(new EventTarget(), { matches: true });
	const matchMedia = vi.fn(() => window as unknown as MediaQueryList);
	vi.stubGlobal('matchMedia', matchMedia);
	const wide = new ScreenQuery('(width >= 64rem)');
	const seen: boolean[] = [];
	const stop = $effect.root(() => {
		$effect(() => void seen.push(wide.current));
	});
	onTestFinished(stop);
	flushSync();
	window.matches = false;
	window.dispatchEvent(new Event('change'));
	flushSync();
	expect(seen).toEqual([true, false]);
	expect(matchMedia).toHaveBeenCalledExactlyOnceWith('(width >= 64rem)');
});
