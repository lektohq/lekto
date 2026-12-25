import { describe, expect, it, vi } from 'vitest';
import { fakeApi } from '#lib/testing/api.ts';
import { ruleOf } from '#lib/testing/rules.ts';
import type { ApiDefinition } from '#lib/rules/model.ts';
import { changeSwitchedOff, createSwitchedOff, GLOBAL } from './save.ts';

const definition = {
	name: 'Muster Telefon',
	priority: 100,
	triggers: ['ingest'],
	conditions: { all: [], not: false },
	actions: []
} satisfies ApiDefinition;
const rule = ruleOf({ name: 'Muster Telefon' });

function stub() {
	const fetch = fakeApi({
		'POST /api/v1/rules': () => ({ ...rule, enabled: false }),
		'PUT /api/v1/rules/r1': () => ({ ...rule, enabled: false })
	});
	vi.stubGlobal('fetch', fetch);
	return fetch;
}

async function sent(fetch: ReturnType<typeof stub>) {
	return Promise.all(
		fetch.mock.calls.map(async ([request]) => ({
			call: `${request.method} ${new URL(request.url).pathname}`,
			body: await request.clone().json()
		}))
	);
}

describe('saving a rule switched off', () => {
	it('creates a new one switched off in one request: it never runs in between', async () => {
		const fetch = stub();
		await createSwitchedOff(GLOBAL, definition);
		const [only, ...more] = await sent(fetch);
		expect(more).toEqual([]);
		expect(only.call).toBe('POST /api/v1/rules');
		expect(only.body).toMatchObject({ scope: 'global', name: 'Muster Telefon', enabled: false });
	});

	it('saves a change switched off in one request', async () => {
		const fetch = stub();
		await changeSwitchedOff(rule, definition, 's1');
		const [only, ...more] = await sent(fetch);
		expect(more).toEqual([]);
		expect(only.call).toBe('PUT /api/v1/rules/r1');
		expect(only.body).toMatchObject({ scope: 'space', space_id: 's1', enabled: false });
	});
});
