import { describe, expect, it, vi } from 'vitest';
import { FormRun } from './form-run.svelte.ts';

describe('the action of a form', () => {
	it('runs once, started again before it is done', async () => {
		const saved = Promise.withResolvers<void>();
		const save = vi.fn(() => saved.promise);
		const done = vi.fn();
		const run = new FormRun();
		const starts = [run.start(save, done), run.start(save, done)];
		expect(run.busy).toBe(true);
		saved.resolve();
		expect(await Promise.all(starts)).toEqual([null, null]);
		expect(save).toHaveBeenCalledOnce();
		expect(done).toHaveBeenCalledOnce();
		expect(run.busy).toBe(false);
	});
});
