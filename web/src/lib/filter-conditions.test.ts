import { waitFor } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
	changeConditions,
	conditionsOfRef,
	dropChanges,
	forgetConditions,
	sealConditions,
	type FilterConditions
} from '#lib/filter-conditions.svelte.ts';
import { NO_FILTERS } from '#lib/filters.ts';
import { knowConditions, sealedAs } from '#lib/testing/refs.ts';
import { fakeApi, inTurn, problem, held, noAnswer } from '#lib/testing/api.ts';
import { elapseUntil, settled } from '#lib/testing/time.ts';

const EMPTY = { all: [], not: false };

beforeEach(forgetConditions);

describe('the conditions behind their references', () => {
	it('asks the API about a reference it has not met, once, and keeps a refusal', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/conditions/r1': () => ({ ref: 'r1', conditions: EMPTY }),
			'GET /api/v1/documents/conditions/r2': () => problem(422)
		});
		vi.stubGlobal('fetch', api);
		expect(conditionsOfRef('r1')).toBeUndefined();
		expect(conditionsOfRef('r2')).toBeUndefined();
		await waitFor(() => expect(conditionsOfRef('r1')).toEqual(EMPTY));
		await waitFor(() => expect(conditionsOfRef('r2')).toBeNull());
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
		await elapseUntil(() => expect(conditionsOfRef('r9')).toEqual(EMPTY));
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
		await waitFor(() => expect(api).toHaveBeenCalledTimes(1));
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

describe('the changes of the conditions', () => {
	const iban: FilterConditions = {
		all: [{ field: 'fact', op: 'present', fact_kind: 'iban' }],
		not: false
	};
	/** Conditions where there were none, and what the page takes of them. */
	function add() {
		const take = vi.fn();
		return {
			take,
			done: changeConditions(
				() => NO_FILTERS,
				() => iban,
				take
			)
		};
	}

	it('go on after one the API refuses', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/conditions': inTurn(
					() => problem(422),
					() => ({ ref: 'r1', conditions: sealedAs(iban) })
				)
			})
		);
		const [refused, next] = [add(), add()];
		await expect(refused.done).rejects.toThrow();
		await next.done;
		expect(refused.take).not.toHaveBeenCalled();
		expect(next.take).toHaveBeenCalledWith({ ...NO_FILTERS, conditions: 'r1' });
	});

	it('leave no conditions once the last one went, and ask the API nothing for it', async () => {
		const api = fakeApi();
		vi.stubGlobal('fetch', api);
		await knowConditions('r0', iban);
		const take = vi.fn();
		await changeConditions(
			() => ({ ...NO_FILTERS, conditions: 'r0' }),
			() => null,
			take
		);
		expect(take).toHaveBeenCalledExactlyOnceWith(NO_FILTERS);
		expect(api).not.toHaveBeenCalled();
	});

	it('are taken no more once the page of their filters is left', async () => {
		const seal = held();
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/conditions': seal.route }));
		const [sealing, waiting] = [add(), add()];
		await waitFor(() => expect(seal.asked).toBe(1));
		dropChanges();
		seal.answer({ ref: 'r1', conditions: sealedAs(iban) });
		await Promise.all([sealing.done, waiting.done]);
		expect(sealing.take).not.toHaveBeenCalled();
		expect(waiting.take).not.toHaveBeenCalled();
		expect(seal.asked).toBe(1);
		// Those of the next page are.
		const next = add();
		await waitFor(() => expect(seal.asked).toBe(2));
		seal.answer({ ref: 'r1', conditions: sealedAs(iban) }, 1);
		await next.done;
		expect(next.take).toHaveBeenCalledWith({ ...NO_FILTERS, conditions: 'r1' });
	});

	it('wait for none of the person before', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/conditions': inTurn(noAnswer, () => ({
					ref: 'r1',
					conditions: sealedAs(iban)
				}))
			})
		);
		add();
		await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
		forgetConditions();
		const next = add();
		await next.done;
		expect(next.take).toHaveBeenCalled();
	});
});
