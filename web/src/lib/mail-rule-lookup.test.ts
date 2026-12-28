import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { loadFolderRuleLookup } from './folder-rule-lookup.ts';
import { loadMailRuleLookup, namesOf } from './mail-rule-lookup.ts';
import { fakeApi, masterData } from '#lib/testing/api.ts';
import { userOf, intakeSpaceOf, documentTypeOf } from '#lib/testing/master-data.ts';

const users = [userOf({ id: 'u1', username: 'erika', display_name: 'Jane Doe' })];
const spaces = [intakeSpaceOf({ id: 's1', name: 'Haushalt' })];
const types = [documentTypeOf({ id: 't1', name: 'E-Mail' })];

describe('the names a mail rule shows', () => {
	it('names a person as a choice names them, spaces and types by name', () => {
		const names = namesOf({ users, spaces, types });
		expect(names.user('u1')).toBe('Jane Doe (erika)');
		expect(names.space('s1')).toBe('Haushalt');
		expect(names.type('t1')).toBe('E-Mail');
	});

	it('names a personal space by its user, not by the name every one of them has', () => {
		const personal = intakeSpaceOf({ id: 's2', name: 'Personal', personal_of: 'u1' });
		const names = namesOf({ users, spaces: [...spaces, personal], types });
		expect(names.space('s2')).toBe('Jane Doe');
	});

	it('says "unknown" for what is gone', () => {
		const names = namesOf({ users, spaces, types });
		expect(names.user('nobody')).toBe(m.rule_unknown());
		expect(names.space(null)).toBe(m.rule_unknown());
		expect(names.type(undefined)).toBe(m.rule_unknown());
	});
});

describe('what a rule of the intake loads', () => {
	it.each([
		['a mail rule', loadMailRuleLookup],
		['a folder rule', loadFolderRuleLookup]
	])('offers %s every space the intake files into', async (_, load) => {
		const found = intakeSpaceOf({ id: 's9', name: 'Verein' });
		vi.stubGlobal('fetch', fakeApi({ ...masterData({ 'intake-spaces': [found] }) }));
		expect((await load()).spaces).toEqual([found]);
	});
});
