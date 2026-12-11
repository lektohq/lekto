import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
	conditionsOf,
	forgetConditions,
	rememberConditions,
	sealConditions
} from '#lib/filter-conditions.svelte.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';

const EMPTY = { all: [], not: false };

beforeEach(forgetConditions);

describe('the conditions behind their references', () => {
	it('asks the API about a reference it has not met, once, and keeps a refusal', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/conditions/r1': () => ({ ref: 'r1', conditions: EMPTY }),
			'GET /api/v1/documents/conditions/r2': () => problem(404)
		});
		vi.stubGlobal('fetch', api);
		expect(conditionsOf('r1')).toBeUndefined();
		expect(conditionsOf('r2')).toBeUndefined();
		await vi.waitFor(() => expect(conditionsOf('r1')).toEqual(EMPTY));
		await vi.waitFor(() => expect(conditionsOf('r2')).toBeNull());
		expect(api).toHaveBeenCalledTimes(2);
	});

	it('forgets every reference, and drops an answer that comes after', async () => {
		let answer: (value: unknown) => void = () => {};
		const never = () => new Promise<Response>(() => {});
		const api = fakeApi(
			{
				'GET /api/v1/documents/conditions/r2': () => new Promise((resolve) => (answer = resolve)),
				'POST /api/v1/documents/conditions': () => ({ ref: 'r3', conditions: EMPTY })
			},
			never
		);
		vi.stubGlobal('fetch', api);
		rememberConditions('r1', EMPTY);
		expect(conditionsOf('r1')).toEqual(EMPTY);
		expect(conditionsOf('r2')).toBeUndefined(); // asks
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		forgetConditions();
		expect(conditionsOf('r1')).toBeUndefined();
		answer({ ref: 'r2', conditions: EMPTY });
		await new Promise((resolve) => setTimeout(resolve, 0));
		// The answer was for the person before: it is not kept (and r2 is asked again).
		expect(conditionsOf('r2')).toBeUndefined();
		forgetConditions();
		await sealConditions(EMPTY);
		expect(conditionsOf('r3')).toEqual(EMPTY);
	});
});
