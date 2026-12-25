import { afterEach, describe, expect, it, vi } from 'vitest';
import { loadPart } from '#lib/app-part.ts';
import { PartGone } from '#lib/errors.ts';
import { updated } from '#lib/testing/app-state.ts';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

describe('loadPart', () => {
	afterEach(() => void vi.restoreAllMocks());
	const lost = new TypeError('Failed to fetch dynamically imported module');

	it('gives what arrives', async () => {
		await expect(loadPart(async () => 'part')).resolves.toBe('part');
	});

	it('says that the part is gone where Lekto was updated meanwhile', async () => {
		vi.spyOn(updated, 'check').mockResolvedValue(true);
		await expect(loadPart(() => Promise.reject(lost))).rejects.toBeInstanceOf(PartGone);
	});

	it('gives any other failure as it is', async () => {
		await expect(loadPart(() => Promise.reject(lost))).rejects.toBe(lost);
		// A fault in the part's own code is no file that is gone.
		const check = vi.spyOn(updated, 'check').mockResolvedValue(true);
		const fault = new TypeError('x is not a function');
		await expect(loadPart(() => Promise.reject(fault))).rejects.toBe(fault);
		expect(check).not.toHaveBeenCalled();
	});
});
