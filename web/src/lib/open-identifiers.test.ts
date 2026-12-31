import { beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRefs, refValue } from '#lib/fact-refs.svelte.ts';
import {
	learnOpenRefs,
	openTotal,
	type OpenIdentifier,
	type OpenPage
} from '#lib/open-identifiers.ts';
import { fakeApi, noAnswer } from '#lib/testing/api.ts';

beforeEach(() => {
	forgetRefs();
	vi.stubGlobal('fetch', fakeApi({}, noAnswer));
});

const IBAN = 'DE89370400440532013000';
const page = {
	items: [
		{ kind: 'iban', ref: 'r1', value: IBAN } as OpenIdentifier,
		{ kind: 'customer_number', ref: 'r2', value: '12345678' } as OpenIdentifier
	]
} as OpenPage;

describe('the values of the open identifiers', () => {
	it('are known to the filter of the documents they link to', async () => {
		expect(await learnOpenRefs(Promise.resolve(page))).toBe(page);
		expect(refValue('iban', 'r1')).toBe(IBAN);
		expect(refValue('customer_number', 'r2')).toBe('12345678');
	});

	it('are not kept for the next person when they come after signing out', async () => {
		let answer: (page: OpenPage) => void = () => {};
		const learned = learnOpenRefs(new Promise((resolve) => (answer = resolve)));
		forgetRefs();
		answer(page);
		expect(await learned).toBe(page);
		expect(refValue('iban', 'r1')).toBeUndefined();
	});
});

describe('how many identifiers are open', () => {
	it('counts the learned and the suggested ones', () => {
		expect(openTotal({ learned: 31, suggested: 2 })).toBe(33);
	});
});
