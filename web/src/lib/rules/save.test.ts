import { describe, expect, it, vi } from 'vitest';
import { calls, fakeApi, sentTo } from '#lib/testing/api.ts';
import { ruleOf } from '#lib/testing/rules.ts';
import type { ApiDefinition } from '#lib/rules/model.ts';
import { changeSwitchedOff, createSwitchedOff, GLOBAL, saveSwitchedOff } from './save.ts';

const definition = {
	name: 'Muster Telefon',
	priority: 100,
	triggers: ['ingest'],
	date: null,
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

const POST = 'POST /api/v1/rules';
const PUT = 'PUT /api/v1/rules/r1';

describe('saving a rule switched off', () => {
	it.each([
		[
			'creates a global one as such',
			() => createSwitchedOff(GLOBAL, definition),
			POST,
			{ scope: 'global' }
		],
		[
			'creates one of a space in that space',
			() => createSwitchedOff('s1', definition),
			POST,
			{ scope: 'space', space_id: 's1' }
		],
		['leaves a changed one where it is', () => changeSwitchedOff(rule, definition), PUT, {}],
		[
			'moves a changed one to all documents',
			() => changeSwitchedOff(rule, definition, GLOBAL),
			PUT,
			{ scope: 'global' }
		],
		[
			'moves a changed one to a space',
			() => changeSwitchedOff(rule, definition, 's1'),
			PUT,
			{ scope: 'space', space_id: 's1' }
		]
	])('%s, in one request: it never runs in between', async (_what, save, route, place) => {
		const fetch = stub();
		await save();
		expect(calls(fetch)).toEqual([route]);
		expect(await sentTo(fetch, route)).toEqual({ ...definition, ...place, enabled: false });
	});

	it.each([
		['a new rule of a channel', null, ['create', { name: 'Muster' }, false]],
		['a stored rule of a channel', 'r1', ['change', 'r1', { name: 'Muster' }, false]]
	])('saves %s switched off', async (_what, id, expected) => {
		const asked: unknown[][] = [];
		const channel = {
			create: async (...args: unknown[]) => asked.push(['create', ...args]),
			change: async (...args: unknown[]) => asked.push(['change', ...args])
		};
		await saveSwitchedOff(channel, id, { name: 'Muster' });
		expect(asked).toEqual([expected]);
	});
});
