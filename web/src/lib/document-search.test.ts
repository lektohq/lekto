import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeApi, held, problem, sentTo, calls } from '#lib/testing/api.ts';
import { listedOf, searchPageOf } from '#lib/testing/documents.ts';
import { elapseUntil } from '#lib/testing/time.ts';
import { TYPING_PAUSE_MS } from './coalesce.ts';
import { searchTyped } from './document-search.ts';

const doc = (id: string, title: string) => ({ id, title });
const RECENT = [doc('a', 'Stromrechnung März'), doc('b', 'Mietvertrag')];

function picker() {
	const shown: ({ id: string; title: string }[] | null)[] = [];
	return {
		shown,
		to: {
			recent: () => RECENT,
			read: (document: { id: string; title: string }) => doc(document.id, document.title),
			show: (found: { id: string; title: string }[] | null) => shown.push(found)
		}
	};
}

beforeEach(() => vi.useFakeTimers());

describe('the documents a picker finds for what was typed', () => {
	it('asks after a pause and shows the hits', async () => {
		const fetchMock = fakeApi({
			'POST /api/v1/documents/search': () =>
				searchPageOf([listedOf({ id: 'c', title: 'Stromrechnung April' })])
		});
		vi.stubGlobal('fetch', fetchMock);
		const { shown, to } = picker();
		searchTyped(' Strom ', to);
		expect(fetchMock).not.toHaveBeenCalled();
		await vi.advanceTimersByTimeAsync(TYPING_PAUSE_MS);
		await elapseUntil(() => expect(shown).toEqual([[doc('c', 'Stromrechnung April')]]));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/search')).toEqual({ q: 'Strom' });
		expect(calls(fetchMock)[0]).toContain('semantic_ratio=0');
		// Enough to choose from.
		expect(calls(fetchMock)[0]).toContain('limit=20');
	});

	it('falls back on the newest ones by their title where the search does not answer', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/search': () => problem(503)
			})
		);
		const { shown, to } = picker();
		searchTyped('miet', to);
		await vi.advanceTimersByTimeAsync(TYPING_PAUSE_MS);
		await elapseUntil(() => expect(shown).toEqual([[doc('b', 'Mietvertrag')]]));
	});

	it('finds nothing where neither the search answers nor the newest ones are read', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/search': () => problem(503) }));
		const { shown, to } = picker();
		searchTyped('miet', { ...to, recent: () => null });
		await vi.advanceTimersByTimeAsync(TYPING_PAUSE_MS);
		await elapseUntil(() => expect(shown).toEqual([null]));
	});

	it.each([
		['answers', () => searchPageOf([listedOf({ id: 'b', title: 'Mietvertrag' })])],
		['fails', () => problem(503)]
	])('shows nothing of a search that %s after the text was changed', async (_, answer) => {
		const late = held();
		const fetchMock = fakeApi({ 'POST /api/v1/documents/search': late.route });
		vi.stubGlobal('fetch', fetchMock);
		const { shown, to } = picker();
		const stop = searchTyped('miet', to);
		await vi.advanceTimersByTimeAsync(TYPING_PAUSE_MS);
		await elapseUntil(() => expect(late.asked).toBe(1));
		stop?.();
		late.answer(answer());
		await vi.advanceTimersByTimeAsync(TYPING_PAUSE_MS);
		expect(shown).toEqual([]);
	});

	it('keeps what was found until the answer, and shows nothing found without a text', async () => {
		const fetchMock = fakeApi({ 'POST /api/v1/documents/search': () => searchPageOf() });
		vi.stubGlobal('fetch', fetchMock);
		const { shown, to } = picker();
		// Typing on: nothing is shown anew before the answer, and the earlier key asks nothing.
		const stop = searchTyped('s', to);
		stop?.();
		searchTyped('st', to);
		expect(shown).toEqual([]);
		await vi.advanceTimersByTimeAsync(TYPING_PAUSE_MS);
		await elapseUntil(() => expect(shown).toEqual([[]]));
		expect(fetchMock).toHaveBeenCalledTimes(1);
		expect(searchTyped('  ', to)).toBeUndefined();
		expect(shown).toEqual([[], null]);
	});
});
