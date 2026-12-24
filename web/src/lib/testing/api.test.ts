// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it, vi } from 'vitest';
import { fakeApi, held, inTurn, masterData, notFound, problem, takeUnrouted } from './api.ts';
import { sentTo } from '#lib/testing/api.ts';

describe('the fake API of the tests', () => {
	it('answers nothing it has no route for, and tells the setup so', async () => {
		const api = fakeApi({ 'GET /api/v1/tags': () => [] });
		expect((await api(new Request('http://lekto/api/v1/tags'))).status).toBe(200);
		const wrong = await api(new Request('http://lekto/api/v1/tags', { method: 'POST' }));
		expect(wrong.status).toBe(501);
		expect((await api(new Request('http://lekto/api/v1/tag'))).status).toBe(501);
		// Taken here; `tests/setup.ts` then finds none.
		expect(takeUnrouted()).toEqual(['POST /api/v1/tags', 'GET /api/v1/tag']);
		expect(takeUnrouted()).toEqual([]);
	});

	it('routes the master data a page reads, each empty unless given', async () => {
		const api = fakeApi(masterData({ tags: [{ id: 't1' }] }));
		const read = async (path: string) =>
			(await api(new Request(`http://lekto/api/v1/${path}`))).json();
		expect(await read('tags')).toEqual([{ id: 't1' }]);
		expect(await read('document-types')).toEqual([]);
	});

	it('holds answers until the test gives them, in turn with others', async () => {
		const late = held();
		const api = fakeApi({ 'GET /api/v1/tags': inTurn(() => ['first'], late.route) });
		const read = async () => (await api(new Request('http://lekto/api/v1/tags'))).json();
		expect(await read()).toEqual(['first']);
		const [second, third] = [read(), read()];
		await vi.waitFor(() => expect(late.asked).toBe(2));
		late.answer(['third'], 1);
		late.answer(['second']);
		expect(await Promise.all([second, third])).toEqual([['second'], ['third']]);
	});

	it('reads back what was sent last to an endpoint, whatever else was asked', async () => {
		const api = fakeApi({
			'GET /api/v1/tags': () => [],
			'POST /api/v1/tags': async (request) => request.json()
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
