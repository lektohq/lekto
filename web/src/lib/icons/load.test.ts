import { describe, expect, it, vi } from 'vitest';

const attempts = vi.hoisted(() => ({ count: 0, file: 0 }));
vi.mock('#lib/icons/curated-modules.ts', () => ({
	curatedModule: (name: string) =>
		name === 'receipt'
			? () => {
					attempts.count += 1;
					return attempts.count === 1
						? Promise.reject(new TypeError('Failed to fetch dynamically imported module'))
						: Promise.resolve({ default: 'the icon' });
				}
			: undefined
}));

// An icon beyond the curated ones: its file fails once, then loads.
vi.mock('/node_modules/@lucide/svelte/dist/icons/air-vent.svelte', () => {
	attempts.file += 1;
	if (attempts.file === 1) throw new TypeError('Failed to fetch dynamically imported module');
	return { default: 'the other icon' };
});

const { loadIcon } = await import('./load.ts');

describe('loading an icon', () => {
	it('tries again after a load that failed, instead of keeping nothing', async () => {
		expect(await loadIcon('receipt')).toBeNull(); // the network dropped
		expect(await loadIcon('receipt')).toBe('the icon');
		expect(await loadIcon('receipt')).toBe('the icon'); // and then kept
		expect(attempts.count).toBe(2);
	});

	it('tries again after a failed load also for an icon beyond the curated ones', async () => {
		expect(await loadIcon('air-vent')).toBeNull(); // the network dropped
		expect(await loadIcon('air-vent')).toBe('the other icon');
		expect(await loadIcon('air-vent')).toBe('the other icon'); // and then kept
		expect(await loadIcon('no-such-icon')).toBeNull();
	});
});
