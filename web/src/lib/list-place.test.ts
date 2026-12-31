import { describe, expect, it, vi } from 'vitest';
import { ListPlace } from './list-place.svelte.ts';
import { returnTo } from './return-to.svelte.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

describe('the place in a list', () => {
	it('is gone to once, when the list says it stands', async () => {
		const scrollTo = vi.fn();
		vi.stubGlobal('scrollTo', scrollTo);
		const place = new ListPlace();
		await place.reach();
		expect(scrollTo).not.toHaveBeenCalled();
		place.want({ y: 1500, loaded: 60 });
		expect(place.wanted).toEqual({ y: 1500, loaded: 60 });
		await place.reach();
		await place.reach();
		expect(scrollTo.mock.calls).toEqual([[0, 1500]]);
		expect(place.wanted).toBeNull();
	});

	it('is gone to only once what loaded stands on the page', async () => {
		const scrollTo = vi.fn();
		vi.stubGlobal('scrollTo', scrollTo);
		const place = new ListPlace();
		place.want({ y: 1500 });
		const reached = place.reach();
		expect(scrollTo).not.toHaveBeenCalled();
		await reached;
		expect(scrollTo).toHaveBeenCalledExactlyOnceWith(0, 1500);
	});

	it('takes nothing else for a place: a history entry may be older', () => {
		const place = new ListPlace();
		for (const other of [undefined, null, 1500, 'top', {}, { y: '12' }, { y: Number.NaN }]) {
			place.want(other);
			expect(place.wanted).toBeNull();
		}
		place.want({ y: 0, loaded: 'many' });
		expect(place.wanted).toEqual({ y: 0, loaded: undefined });
	});

	it('goes with the way back from a document, for each list its own', () => {
		expect(returnTo.inboxState).toEqual({});
		expect(returnTo.state).not.toHaveProperty('place');
		returnTo.rememberPlace('documents', { y: 1500 });
		returnTo.rememberPlace('inbox', { y: 900, loaded: 60 });
		expect(returnTo.state.place).toEqual({ y: 1500 });
		expect(returnTo.inboxState).toEqual({ place: { y: 900, loaded: 60 } });
		const list = { pathname: '/ui/documents', search: '?tag=t1' };
		returnTo.rememberDocuments(list, { words: 'Strom', wordsOnly: true, sort: 'title' });
		expect(returnTo.documents).toBe('/ui/documents?tag=t1');
		expect(returnTo.state).toEqual({ words: 'Strom', sort: 'title', place: { y: 1500 } });
		// The neighbours of a document are asked for as the list was: by its words alone.
		expect(returnTo.list?.wordsOnly).toBe(true);
	});

	it('gives the document shown last to the list that opens next, to no later one', () => {
		returnTo.rememberDocument('d1', ['d1', 'd2']);
		expect(returnTo.takeDocument()).toEqual({ id: 'd1', order: ['d1', 'd2'] });
		expect(returnTo.takeDocument()).toBeNull();
	});
});
