import { describe, expect, it } from 'vitest';
import { problem, problemOf } from '#lib/testing/api.ts';
import { apiError, readProblem, retryAfterSeconds } from './problem.ts';

describe('readProblem', () => {
	it('reads problem details', async () => {
		const response = problem(404, { detail: 'No.' });
		expect(await readProblem(response)).toMatchObject({ status: 404, detail: 'No.' });
		// The body stays readable.
		expect(response.bodyUsed).toBe(false);
	});

	it('ignores other bodies', async () => {
		expect(await readProblem(new Response('oops', { status: 502 }))).toBeNull();
		const plain = new Response('{"x":1}', { headers: { 'content-type': 'application/json' } });
		expect(await readProblem(plain)).toBeNull();
		const broken = new Response('{', { headers: { 'content-type': 'application/json' } });
		expect(await readProblem(broken)).toBeNull();
	});
});

describe('retryAfterSeconds', () => {
	it('reads seconds', () => {
		const response = new Response(null, { status: 429, headers: { 'retry-after': '30' } });
		expect(retryAfterSeconds(response)).toBe(30);
	});

	it('reads an HTTP date, a begun second as a whole one, a past date as no wait', () => {
		const now = Date.parse('2026-10-08T12:00:00Z');
		const response = new Response(null, {
			status: 429,
			headers: { 'retry-after': 'Thu, 08 Oct 2026 12:01:30 GMT' }
		});
		expect(retryAfterSeconds(response, now)).toBe(90);
		expect(retryAfterSeconds(response, now + 500)).toBe(90);
		expect(retryAfterSeconds(response, now + 120_000)).toBe(0);
	});

	it('is null without a usable header', () => {
		expect(retryAfterSeconds(new Response(null, { status: 429 }))).toBeNull();
		const garbage = new Response(null, { status: 429, headers: { 'retry-after': 'soon' } });
		expect(retryAfterSeconds(garbage)).toBeNull();
	});
});

describe('apiError', () => {
	it('takes the body the client already read', async () => {
		const response = new Response(null, { status: 503 });
		const body = problemOf(503, { detail: 'db' });
		const error = await apiError(response, body);
		expect(error.problem?.detail).toBe('db');
		// Its detail says more than its title.
		expect(error.message).toBe('db');
		expect((await apiError(response, 'not a problem')).problem).toBeNull();
	});

	it('carries status, problem and the wait', async () => {
		const response = problem(429, { detail: null }, { 'retry-after': '5' });
		const error = await apiError(response);
		expect(error.status).toBe(429);
		expect(error.retryAfter).toBe(5);
		expect(error.message).toBe('Too Many Requests');
	});
});
