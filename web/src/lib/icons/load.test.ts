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
			: name === 'piggy-bank'
				? () => Promise.resolve({ default: 'the curated icon' })
				: undefined
}));

// The map of every Lucide icon: how often it is loaded, and the names looked up in it.
const index = vi.hoisted(() => ({ loads: 0, lookups: [] as string[] }));
vi.mock('#lib/icons/lucide.ts', async (importOriginal) => {
	index.loads += 1;
	const actual = await importOriginal<typeof import('#lib/icons/lucide.ts')>();
	return {
		...actual,
		lucideModule: (name: string) => {
			index.lookups.push(name);
			return actual.lucideModule(name);
		}
	};
});

// An icon beyond the curated ones: its file fails once, then loads.
vi.mock('/node_modules/@lucide/svelte/dist/icons/air-vent.svelte', () => {
	attempts.file += 1;
	if (attempts.file === 1) throw new TypeError('Failed to fetch dynamically imported module');
	return { default: 'the other icon' };
});

const { loadIcon } = await import('./load.ts');

describe('loading an icon', () => {
	it('loads one offered first from the small map, others from the index, loaded once', async () => {
		expect(await loadIcon('piggy-bank')).toBe('the curated icon');
		expect(index.loads).toBe(0);
		expect(await loadIcon('rocket')).not.toBeNull();
		expect(await loadIcon('house')).not.toBeNull();
		expect(index.lookups).not.toContain('piggy-bank');
		expect(index.lookups.filter((name) => name === 'rocket')).toEqual(['rocket']);
		expect(index.loads).toBe(1);
	});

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
