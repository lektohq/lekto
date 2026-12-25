import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { namesOf } from './mail-rule-lookup.ts';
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
