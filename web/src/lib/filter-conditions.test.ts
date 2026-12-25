import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
	conditionsOfRef,
	forgetConditions,
	sealConditions
} from '#lib/filter-conditions.svelte.ts';
import { knowConditions } from '#lib/testing/refs.ts';
import { fakeApi, problem, held, noAnswer } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';

const EMPTY = { all: [], not: false };

beforeEach(forgetConditions);
afterEach(() => vi.useRealTimers());

describe('the conditions behind their references', () => {
	it('asks the API about a reference it has not met, once, and keeps a refusal', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/conditions/r1': () => ({ ref: 'r1', conditions: EMPTY }),
			'GET /api/v1/documents/conditions/r2': () => problem(404)
		});
		vi.stubGlobal('fetch', api);
		expect(conditionsOfRef('r1')).toBeUndefined();
		expect(conditionsOfRef('r2')).toBeUndefined();
		await vi.waitFor(() => expect(conditionsOfRef('r1')).toEqual(EMPTY));
		await vi.waitFor(() => expect(conditionsOfRef('r2')).toBeNull());
		expect(api).toHaveBeenCalledTimes(2);
	});

	it('asks again after no answer came', async () => {
		let online = false;
		const api = fakeApi({
			'GET /api/v1/documents/conditions/r9': () => {
				if (!online) throw new TypeError('Failed to fetch');
				return { ref: 'r9', conditions: EMPTY };
			}
		});
		vi.stubGlobal('fetch', api);
		vi.useFakeTimers();
		expect(conditionsOfRef('r9')).toBeUndefined();
		await vi.advanceTimersByTimeAsync(0);
		online = true;
		await vi.advanceTimersByTimeAsync(6_000); // the first wait, at its longest
		expect(conditionsOfRef('r9')).toBeUndefined(); // asked again: the first never arrived
		vi.useRealTimers();
		await vi.waitFor(() => expect(conditionsOfRef('r9')).toEqual(EMPTY));
		expect(api).toHaveBeenCalledTimes(2);
	});

	it('forgets every reference, and drops an answer that comes after', async () => {
		const late = held();
		const api = fakeApi(
			{
				'GET /api/v1/documents/conditions/r2': late.route,
				'POST /api/v1/documents/conditions': () => ({ ref: 'r3', conditions: EMPTY })
			},
			noAnswer
		);
		vi.stubGlobal('fetch', api);
		await knowConditions('r1', EMPTY);
		expect(conditionsOfRef('r1')).toEqual(EMPTY);
		expect(conditionsOfRef('r2')).toBeUndefined(); // asks
		await vi.waitFor(() => expect(api).toHaveBeenCalledTimes(1));
		forgetConditions();
		late.answer({ ref: 'r2', conditions: EMPTY });
		await settled();
		expect(conditionsOfRef('r1')).toBeUndefined();
		// The answer was for the person before: it is not kept (and r2 is asked again).
		expect(conditionsOfRef('r2')).toBeUndefined();
		forgetConditions();
		await sealConditions(EMPTY);
		expect(conditionsOfRef('r3')).toEqual(EMPTY);
	});
});
