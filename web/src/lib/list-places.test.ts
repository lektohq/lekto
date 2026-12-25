import { afterEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { session } from '#lib/session.svelte.ts';
import { listedOf } from '#lib/testing/documents.ts';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { listPlaces, SEARCH_PAGE_MAX } from './list-places.ts';

afterEach(() => session.clear());

describe('the documents of the list a document was opened from', () => {
	it('reads the order of the list, with its filters, sort and selection', async () => {
		signIn('admin');
		const api = fakeApi({
			'GET /api/v1/documents/order': () => ({ ids: ['a', 'b'], total: 1204 })
		});
		vi.stubGlobal('fetch', api);
		expect(await listPlaces('/ui/documents?contact=k1&sort=title&page=3', '', true)).toEqual({
			places: [{ id: 'a' }, { id: 'b' }],
			total: 1204
		});
		const field = '01a168c2-d0cc-73f9-b6a1-5c0e58e82940';
		const selected = 'ids=9b653410&ids=54229b65';
		await listPlaces(`/ui/documents?${selected}&sort=-field&sort_field=${field}`, '', false);
		expect(calls(api)).toEqual([
			'GET /api/v1/documents/order?contact_id=k1&all_users=true&sort=title',
			`GET /api/v1/documents/order?${selected}&sort=-field&sort_field_id=${field}`
		]);
	});

	it('reads the hits of a search, as far as it looks', async () => {
		const page = (offset: number) =>
			Array.from({ length: SEARCH_PAGE_MAX }, (_, n) => ({
				document: listedOf({ id: `d${offset + n}` }),
				score: null,
				snippet: []
			}));
		const api = fakeApi({
			'POST /api/v1/documents/search': (_, url) =>
				({
					items: page(Number(url.searchParams.get('offset'))),
					estimated_total: 5000,
					total_at_least: false,
					word_total: 5000,
					next_offset: null,
					semantic: false,
					mode: 'words',
					reason: null,
					meaning_pending: false
				}) satisfies components['schemas']['SearchResultPage']
		});
		vi.stubGlobal('fetch', api);
		const { places, total } = await listPlaces('/ui/documents?tag=t1', 'Strom', false);
		expect([places.length, total]).toEqual([200, 200]);
		expect(places[150]).toEqual({ id: 'd150' });
		// The filters and the sort of the list, page by page.
		expect(calls(api)).toEqual([
			'POST /api/v1/documents/search?tag_id=t1&sort=relevance&offset=0&limit=100',
			'POST /api/v1/documents/search?tag_id=t1&sort=relevance&offset=100&limit=100'
		]);
		const sent = await Promise.all(api.mock.calls.map(([request]) => request.clone().json()));
		expect(sent).toEqual([{ q: 'Strom' }, { q: 'Strom' }]);
	});

	it('searches by words alone where the list stayed by words', async () => {
		const api = fakeApi({
			'POST /api/v1/documents/search': () => ({
				items: [],
				estimated_total: 0,
				word_total: 0,
				next_offset: null,
				semantic: false,
				mode: 'words',
				reason: null,
				meaning_pending: false
			})
		});
		vi.stubGlobal('fetch', api);
		await listPlaces('/ui/documents', 'Strom', false, true);
		expect(calls(api)).toEqual([
			'POST /api/v1/documents/search?sort=relevance&offset=0&limit=100&semantic_ratio=0'
		]);
	});
});
