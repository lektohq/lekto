import { describe, expect, it, vi } from 'vitest';
import { calls, fakeApi, inTurn, problem } from '#lib/testing/api.ts';
import { CATALOG } from '#lib/testing/fact-kinds.ts';

describe('the kinds of facts', () => {
	it('are asked for again after a failure, and once they are there no more', async () => {
		// Every other test has them from the start (`tests/setup.ts`).
		vi.resetModules();
		const { factKinds } = await import('#lib/fact-kinds.svelte.ts');
		const api = fakeApi({
			'GET /api/v1/fact-kinds': inTurn(
				() => problem(500, { detail: 'later' }),
				() => CATALOG
			)
		});
		vi.stubGlobal('fetch', api);
		await expect(factKinds.load()).rejects.toThrow('later');
		expect(factKinds.list).toEqual([]);
		await factKinds.load();
		await factKinds.load();
		expect(factKinds.list).toEqual(CATALOG);
		expect(calls(api)).toHaveLength(2);
	});
});
