import { tick } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { dropEntry, entryOf, leaveEntry, pushEntry } from './history-state.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => goTo('/ui/admin/master-data'));

describe('a key of the history entry', () => {
	it('stays one object while what it holds stays the same', () => {
		const identifier = entryOf('identifier');
		goTo('/ui/admin/master-data', {}, { identifier: { kind: 'iban', ref: 'r1' } });
		const first = identifier();
		expect(first).toEqual({ kind: 'iban', ref: 'r1' });
		// The Beam opens over it: the entry is new, every key in it too.
		testPage.state = {
			identifier: { kind: 'iban', ref: 'r1' },
			beam: { ids: ['a'], index: 0, from: 'Kennungen' }
		};
		expect(identifier()).toBe(first);
		testPage.state = { identifier: { kind: 'iban' as const, ref: 'r2' } };
		expect(identifier()).toEqual({ kind: 'iban', ref: 'r2' });
		testPage.state = {};
		expect(identifier()).toBeUndefined();
	});
});

describe('closing what stands in the history entry', () => {
	const open = { identifier: { kind: 'iban' as const, ref: 'r1' } };

	it('goes back over an entry this page made, and only once', () => {
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		pushEntry('identifier', open.identifier);
		goTo('/ui/admin/master-data', {}, open);
		dropEntry('identifier');
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
		// The forward button brought it back: the entry before is no longer known to be this one's.
		vi.mocked(goto).mockClear();
		dropEntry('identifier');
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({ replace: true, state: {} });
	});

	it('does nothing where nothing is open', () => {
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		vi.mocked(goto).mockClear();
		dropEntry('identifier');
		expect(goto).not.toHaveBeenCalled();
		expect(back).not.toHaveBeenCalled();
	});
});

describe('leaving what stands in the history entry before a jump', () => {
	const open = { identifier: { kind: 'iban' as const, ref: 'r1' } };

	it('goes back over an entry this page made, once, and waits until the browser is there', async () => {
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		pushEntry('identifier', open.identifier);
		goTo('/ui/admin/master-data', {}, open);
		const there = vi.fn();
		const leaving = leaveEntry('identifier').then(there);
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
		await tick();
		expect(there).not.toHaveBeenCalled();
		window.dispatchEvent(new PopStateEvent('popstate'));
		await leaving;
		await leaveEntry('identifier');
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
	});

	it('leaves an entry a reload restored, or none, as it is', async () => {
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		goTo('/ui/admin/master-data', {}, open);
		await leaveEntry('identifier');
		// Left by the back button already.
		pushEntry('identifier', open.identifier);
		testPage.state = {};
		await leaveEntry('identifier');
		expect(back).not.toHaveBeenCalled();
	});
});
