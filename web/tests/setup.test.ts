import { describe, expect, it, vi } from 'vitest';
import { fakeApi } from '#lib/testing/api.ts';

const ask = (path: string) => new Request(`http://localhost${path}`);

// `it.fails`: each of these would pass but for `tests/setup.ts`.
describe('a test fails', () => {
	it.fails('for a request its fake API has no route for', async () => {
		await fakeApi({})(ask('/api/v1/tags'));
	});

	it.fails('for an answer the API would not give', async () => {
		await fakeApi({ 'GET /api/v1/tags': () => ({}) })(ask('/api/v1/tags'));
	});

	it.fails('for a warning of Svelte', () => {
		console.warn('%c[svelte] ownership_invalid_mutation\n%cMutating unbound props', '', '');
	});
});

describe('what a test leaves behind', () => {
	it('is a spy, a clock and something stored', () => {
		vi.spyOn(Math, 'random').mockReturnValue(2);
		vi.useFakeTimers({ now: 0 });
		localStorage.setItem('left', 'here');
		sessionStorage.setItem('left', 'here');
		expect([Math.random(), Date.now()]).toEqual([2, 0]);
	});

	it('does not meet the next one', () => {
		expect(Math.random()).toBeLessThan(1);
		expect(vi.isFakeTimers()).toBe(false);
		expect([localStorage.length, sessionStorage.length]).toEqual([0, 0]);
	});
});
