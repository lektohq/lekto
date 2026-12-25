// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { waitFor } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import {
	fakeApi,
	held,
	inTurn,
	json,
	masterData,
	notFound,
	problem,
	sentTo,
	takeSlips
} from './api.ts';
import { tagOf } from './master-data.ts';

describe('the fake API of the tests', () => {
	it('answers nothing it has no route for, and tells the setup so', async () => {
		const api = fakeApi({ 'GET /api/v1/tags': () => [] });
		expect((await api(new Request('http://lekto/api/v1/tags'))).status).toBe(200);
		const wrong = await api(new Request('http://lekto/api/v1/tags', { method: 'POST' }));
		expect(wrong.status).toBe(501);
		expect((await api(new Request('http://lekto/api/v1/tag'))).status).toBe(501);
		// Taken here; `tests/setup.ts` then finds none.
		const test = expect.getState().currentTestName;
		expect(takeSlips()).toEqual([
			{ test, what: 'no route in the fake: POST /api/v1/tags' },
			{ test, what: 'no route in the fake: GET /api/v1/tag' }
		]);
		expect(takeSlips()).toEqual([]);
	});

	it('routes the master data a page reads, each empty unless given', async () => {
		const tags = [tagOf({ id: 't1' })];
		const api = fakeApi(masterData({ tags }));
		const read = async (path: string) =>
			(await api(new Request(`http://lekto/api/v1/${path}`))).json();
		expect(await read('tags')).toEqual(tags);
		expect(await read('document-types')).toEqual([]);
	});

	it('holds answers until the test gives them, in turn with others', async () => {
		const late = held();
		const [first, second, third] = ['a', 'b', 'c'].map((id) => [tagOf({ id })]);
		const api = fakeApi({ 'GET /api/v1/tags': inTurn(() => first, late.route) });
		const read = async () => (await api(new Request('http://lekto/api/v1/tags'))).json();
		expect(await read()).toEqual(first);
		const waiting = [read(), read()];
		await waitFor(() => expect(late.asked).toBe(2));
		late.answer(third, 1);
		late.answer(second);
		expect(await Promise.all(waiting)).toEqual([second, third]);
	});

	it('answers with the status the API has there, unless a route says another', async () => {
		const api = fakeApi({
			'POST /api/v1/tags': () => tagOf({ id: 't1' }),
			'GET /api/v1/tags': () => json([]),
			'DELETE /api/v1/tags/t1': () => undefined,
			'DELETE /api/v1/tags/t2': () => notFound('tag', 't2')
		});
		const status = async (method: string, path: string) =>
			(await api(new Request(`http://lekto/api/v1/${path}`, { method }))).status;
		expect(await status('POST', 'tags')).toBe(201);
		expect(await status('GET', 'tags')).toBe(200);
		expect(await status('DELETE', 'tags/t1')).toBe(204);
		expect(await status('DELETE', 'tags/t2')).toBe(404);
		expect(takeSlips()).toEqual([]);
	});

	it('tells what the API would not answer, but leaves a response made by hand alone', async () => {
		const api = fakeApi({
			'GET /api/v1/tags': () => ({}),
			'POST /api/v1/tags': () => json(tagOf({ id: 't1' }), 200),
			'DELETE /api/v1/tags/t1': () => problem(503),
			'GET /api/v1/fields': () => new Response('<html></html>', { status: 502 })
		});
		const ask = (method: string, path: string) =>
			api(new Request(`http://lekto/api/v1/${path}`, { method }));
		await ask('GET', 'tags');
		await ask('POST', 'tags');
		await ask('DELETE', 'tags/t1');
		expect((await ask('GET', 'fields')).status).toBe(502);
		expect(takeSlips().map(({ what }) => what)).toEqual([
			'the API does not answer so: GET /api/v1/tags: the body is object, not array',
			expect.stringMatching(/: POST \/api\/v1\/tags: status 200, not 201, /),
			expect.stringMatching(/: DELETE \/api\/v1\/tags\/t1: status 503, not 204, /)
		]);
	});

	it('reads back what was sent last to an endpoint, whatever else was asked', async () => {
		const api = fakeApi({
			'GET /api/v1/tags': () => [],
			'POST /api/v1/tags': () => tagOf({ id: 't1' })
		});
		const post = (name: string) =>
			api(
				new Request('http://lekto/api/v1/tags?dry=1', {
					method: 'POST',
					body: JSON.stringify({ name })
				})
			);
		await post('a');
		await post('b');
		await api(new Request('http://lekto/api/v1/tags'));
		await expect(sentTo(api, 'PATCH /api/v1/tags')).rejects.toThrow('POST /api/v1/tags?dry=1');
		expect(await sentTo(api, 'POST /api/v1/tags')).toEqual({ name: 'b' });
	});

	it('builds a problem as the API sends it: no null, the reason with its code', async () => {
		expect(await notFound('mailbox', 'm1').json()).toEqual({
			type: 'about:blank',
			title: 'Not Found',
			status: 404,
			detail: 'mailbox m1 not found',
			reason: { code: 'not_found', params: { kind: 'mailbox', id: 'm1' } }
		});
		const refused = problem(422, {
			errors: [{ field: 'name', code: 'input_too_long', params: { max: 200 }, message: 'long' }]
		});
		expect(refused.headers.get('content-type')).toBe('application/problem+json');
		expect(await refused.json()).toMatchObject({
			detail: 'name: long',
			errors: [{ field: 'name', message: 'long', reason: { code: 'input_too_long' } }]
		});
	});
});
