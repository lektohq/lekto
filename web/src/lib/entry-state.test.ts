import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { session } from '#lib/session.svelte.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { entryState, ownState } from './entry-state.ts';
import { gotoWithState } from './held-state.ts';
import { pushEntry } from './history-state.ts';
import { jumpTo } from './way-back.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	vi.mocked(goto).mockReset();
	session.clear();
	goTo('/ui/documents');
});

/** The state of the history entry the last navigation made. */
const written = () => vi.mocked(goto).mock.lastCall![1]!.state;

describe('the state of a history entry', () => {
	it('counts for the user it was kept for, and for no one else', () => {
		signIn('user', { id: 'u1' });
		goTo('/ui/documents/a', {}, ownState({ from: { label: 'Mietvertrag' } }));
		expect(entryState().from).toEqual({ label: 'Mietvertrag' });
		session.clear();
		expect(entryState()).toEqual({});
		signIn('user', { id: 'u2' });
		expect(entryState()).toEqual({});
		signIn('user', { id: 'u1' });
		expect(entryState().from).toEqual({ label: 'Mietvertrag' });
	});

	it('names its user whichever way it is written, and takes over nothing of someone else', () => {
		signIn('user', { id: 'u1' });
		const beam = { ids: ['a'], index: 0, from: 'Mietvertrag' };
		void gotoWithState('/ui/documents', { words: 'Strom' });
		expect(written()).toEqual({ words: 'Strom', by: 'u1' });
		void jumpTo('/ui/documents/a', 'Mietvertrag');
		expect(written()).toEqual({ from: { label: 'Mietvertrag' }, by: 'u1' });
		testPage.state = ownState({ words: 'Strom' });
		pushEntry('beam', beam);
		expect(written()).toEqual({ words: 'Strom', beam, by: 'u1' });

		signIn('user', { id: 'u2' });
		pushEntry('identifier', { kind: 'iban', ref: 'r1' });
		expect(written()).toEqual({ identifier: { kind: 'iban', ref: 'r1' }, by: 'u2' });
	});
});
