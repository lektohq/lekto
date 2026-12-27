import { describe, expect, it, vi } from 'vitest';
import { unsaved } from './unsaved.svelte.ts';

describe('the question about what is unsaved', () => {
	it('is answered by the guard that asks it alone', async () => {
		const going = vi.fn();
		const staying = vi.fn();
		unsaved.ask('form', going, staying);
		// Another form that goes leaves the question standing.
		unsaved.close('other');
		expect(unsaved.owner).toBe('form');
		expect(staying).not.toHaveBeenCalled();
		await unsaved.discard('form');
		expect(going).toHaveBeenCalledOnce();
		expect(unsaved.owner).toBeNull();
		expect(staying).not.toHaveBeenCalled();
	});
});
