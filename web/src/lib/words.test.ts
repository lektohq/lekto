import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { session } from '#lib/session.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { entryWords, gotoSearching } from './words.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	vi.mocked(goto).mockReset();
	session.clear();
	goTo('/ui/documents');
});

/** Search for `words`, and stand on the history entry the search made. */
async function search(words: string) {
	await gotoSearching('/ui/documents', words);
	const [href, options] = vi.mocked(goto).mock.lastCall!;
	goTo(String(href), {}, options!.state);
}

describe('the words of a history entry', () => {
	it('are those searched for, never in the address', async () => {
		signIn('user', { id: 'u1' });
		await search(' Strom ');
		expect(entryWords()).toBe('Strom');
		expect(vi.mocked(goto).mock.lastCall![0]).toBe('/ui/documents');
		// A search for nothing is a search too: it stands against the words of a lens.
		await search('');
		expect(entryWords()).toBe('');
	});

	it('are none where no search led, and count for no one but who searched', async () => {
		signIn('user', { id: 'u1' });
		expect(entryWords()).toBeUndefined();
		await search('Strom');
		signIn('user', { id: 'u2' });
		expect(entryWords()).toBeUndefined();
	});
});
