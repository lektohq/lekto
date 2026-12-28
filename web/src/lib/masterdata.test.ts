import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, masterData } from '#lib/testing/api.ts';
import { memberOf, userOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf, webhookOf } from '#lib/testing/system.ts';
import {
	byId,
	foreignSpace,
	holderOf,
	loadRuleLookup,
	spaceLabel,
	spaceNameFor,
	spaceOptions,
	userChoice,
	userChoices,
	userLabel,
	userName,
	type Space
} from './masterdata.svelte.ts';

const users = [
	{ id: 'u1', username: 'john', role: 'user' as const, personal_space_id: 'mine', active: true },
	{ id: 'u2', username: 'erika', role: 'user' as const, personal_space_id: 'erika', active: true },
	{ id: 'u3', username: 'bob', role: 'user' as const, personal_space_id: 'bobs', active: true }
];
const space = (id: string, changes: Partial<Space> = {}): Space => ({
	id,
	name: 'Personal',
	personal_of: null,
	description: null,
	role: 'edit',
	members: [memberOf('u1', { username: 'john' })],
	created_at: '2026-10-21T08:00:00Z',
	version: 1,
	...changes
});

const mine = space('mine', { personal_of: 'u1' });
const house = space('house', { name: 'Haushalt' });
const erika = space('erika', {
	personal_of: 'u2',
	role: 'read',
	members: [
		memberOf('u2', { username: 'erika' }),
		memberOf('u1', { username: 'john', role: 'read' })
	]
});

describe('spaces by name', () => {
	it('names a personal space "Personal" for its user and by the user for others', () => {
		expect(spaceLabel(mine, users, 'u1')).toBe(m.space_personal());
		expect(spaceLabel(mine, users, 'u2')).toBe('john');
		expect(spaceLabel(house, users, 'u1')).toBe('Haushalt');
	});

	it('names a space the caller sees, another user by that user, the rest as unseen', () => {
		const lookup = { spaces: [mine, house], users };
		expect(spaceNameFor('house', lookup, 'u1')).toBe('Haushalt');
		expect(spaceNameFor('mine', lookup, 'u1')).toBe(m.space_personal());
		// bob's personal space is no space of john's, yet named by its user.
		expect(spaceNameFor('bobs', lookup, 'u1')).toBe('bob');
		expect(spaceNameFor('gone', lookup, 'u1')).toBe(m.space_unseen());
		expect(spaceNameFor('gone', lookup, 'u1', '')).toBe('');
		expect(spaceNameFor('house', null, 'u1')).toBe(m.space_unseen());
		expect(holderOf(users, 'erika')?.username).toBe('erika');
	});

	it('names a space only where the caller is no member (an admin looking at others)', () => {
		const lookup = { spaces: [mine, house, erika], users };
		expect(foreignSpace('house', lookup, 'u1')).toBeNull();
		expect(foreignSpace('house', lookup, 'u3')).toBe('Haushalt');
		expect(foreignSpace('mine', lookup, 'u3')).toBe('john');
		expect(foreignSpace('gone', lookup, 'u3')).toBeNull();
	});

	it('offers the edited spaces, then hand-overs to every other user', () => {
		// bob's personal space is not listed for john; a hand-over needs no membership.
		expect(spaceOptions([mine, house, erika], users, users[0])).toEqual([
			{ value: 'mine', label: m.space_personal() },
			{ value: 'house', label: 'Haushalt' },
			{ value: 'erika', label: m.move_hand_over({ name: 'erika' }) },
			{ value: 'bobs', label: m.move_hand_over({ name: 'bob' }) }
		]);
	});

	it('offers a space once, also one that would be a hand-over besides', () => {
		const bobs = space('bobs', { personal_of: 'u3' });
		expect(spaceOptions([bobs], users, users[0]).map((option) => option.value)).toEqual([
			'bobs',
			'erika'
		]);
	});

	it('calls the own space "Personal" also where it is not listed', () => {
		expect(spaceNameFor('mine', { spaces: [], users }, 'u1')).toBe(m.space_personal());
	});

	it('offers the personal space of another user as a hand-over, also one the caller edits', () => {
		// Also of a deactivated user: it stays the caller's to move into.
		const bobs = space('bobs', { personal_of: 'u3' });
		const gone = users.map((user) => (user.id === 'u3' ? { ...user, active: false } : user));
		expect(spaceOptions([bobs, mine, house], gone, users[0])).toEqual([
			{ value: 'mine', label: m.space_personal() },
			{ value: 'house', label: 'Haushalt' },
			{
				value: 'bobs',
				label: m.move_hand_over({ name: m.user_deactivated_name({ name: 'bob' }) })
			},
			{ value: 'erika', label: m.move_hand_over({ name: 'erika' }) }
		]);
		// Its user is not among those the caller may know.
		expect(spaceOptions([bobs], [], users[0])).toEqual([
			{ value: 'bobs', label: m.move_hand_over({ name: m.user_unknown() }) }
		]);
	});
});

describe('the names of users', () => {
	it('shows the display name, else the username', () => {
		const named = { id: 'u4', username: 'jane', display_name: 'Jane Doe', active: true };
		expect(userLabel(named)).toBe('Jane Doe');
		expect(userLabel({ username: 'jane', display_name: null })).toBe('jane');
		expect(userName([...users, named], 'u4')).toBe('Jane Doe');
		expect(userName(users, 'nobody')).toBe(m.user_unknown());
		expect(userName(users, null)).toBe(m.user_unknown());
		expect(spaceLabel({ name: 'Personal', personal_of: 'u4' }, [named], 'u1')).toBe('Jane Doe');
	});

	it('marks a deleted user where the history names them', () => {
		const deleted = {
			username: 'jane',
			display_name: 'Jane Doe',
			deleted_at: '2026-12-11T09:00:00Z'
		};
		expect(userLabel(deleted)).toBe(m.user_deleted_name({ name: 'Jane Doe' }));
		expect(userChoice({ ...deleted, display_name: 'John Doe' })).toBe(
			m.user_deleted_name({ name: 'John Doe (jane)' })
		);
		expect(userLabel({ ...deleted, deleted_at: null })).toBe('Jane Doe');
	});
});

describe('a user offered for a choice', () => {
	it('shows the username beside a display name that differs', () => {
		expect(userChoice({ username: 'bob', display_name: 'erika' })).toBe('erika (bob)');
		expect(userChoice({ username: 'erika', display_name: 'Erika' })).toBe('Erika');
		expect(userChoice({ username: 'erika', display_name: null })).toBe('erika');
	});

	it('marks a deactivated user, who stands there only as the choice made before', () => {
		expect(userChoice({ username: 'bob', display_name: 'erika', active: false })).toBe(
			m.user_deactivated_name({ name: 'erika (bob)' })
		);
		expect(userChoice({ username: 'erika', active: true })).toBe('erika');
		// A deleted user is deactivated too, and marked as deleted.
		expect(
			userChoice({ username: 'erika', active: false, deleted_at: '2026-12-11T09:00:00Z' })
		).toBe(m.user_deleted_name({ name: 'erika' }));
	});

	it('is an active one, or one the choice made before names', () => {
		const people = [
			userOf({ id: 'u1', username: 'erika' }),
			userOf({ id: 'u2', username: 'jane', active: false }),
			userOf({ id: 'u3', username: 'john', active: false }),
			userOf({
				id: 'u4',
				username: 'mustermann',
				active: false,
				deleted_at: '2026-12-01T08:00:00Z'
			})
		];
		const erika = { value: 'u1', label: 'erika' };
		expect(userChoices(people)).toEqual([erika]);
		expect(userChoices(people, ['u2', null])).toEqual([
			erika,
			{ value: 'u2', label: m.user_deactivated_name({ name: 'jane' }) }
		]);
	});
});

describe('the index of a list', () => {
	it('finds an entry by id, once built, and anew for a list loaded anew', () => {
		const index = byId(users);
		expect(index.get('u2')).toBe(users[1]);
		expect(index.get('nobody')).toBeUndefined();
		// Built once per list: the cards of a grid share it.
		expect(byId(users)).toBe(index);
		// A new list (the lookup loaded again) gets its own.
		const reloaded = [...users, { ...users[0], id: 'u9' }];
		expect(byId(reloaded)).not.toBe(index);
		expect(byId(reloaded).get('u9')?.id).toBe('u9');
		expect(index.get('u9')).toBeUndefined();
	});
});

describe('loadRuleLookup', () => {
	afterEach(() => session.clear());

	const MAILBOX = mailboxOf({ id: 'mb1', name: 'Post', status: { keywords: ['rechnung'] } });
	const FOLDER = folderOf({ id: 'f1', name: 'Scans' });
	const serve = () => {
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/mailboxes': () => [MAILBOX],
			'GET /api/v1/intake-folders': () => [FOLDER]
		});
		vi.stubGlobal('fetch', api);
		return api;
	};

	it('reads the mailboxes and the intake folders for who may manage the intake', async () => {
		signIn('user', { roles: ['manage:intake'] });
		const api = serve();
		const lookup = await loadRuleLookup();
		expect(lookup.mailboxes).toEqual([{ id: 'mb1', name: 'Post', keywords: ['rechnung'] }]);
		expect(lookup.folders).toEqual([{ id: 'f1', name: 'Scans' }]);
		expect(calls(api)).toContain('GET /api/v1/mailboxes');
	});

	it('keeps the owner of each webhook', async () => {
		signIn('user');
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/webhooks': () => [webhookOf({ id: 'w1', name: 'Archiv', owner_id: 'u2' })]
		});
		vi.stubGlobal('fetch', api);
		expect((await loadRuleLookup()).webhooks).toEqual([
			{ id: 'w1', name: 'Archiv', owner_id: 'u2' }
		]);
	});

	it.each([
		['an admin who includes all users', true, 'GET /api/v1/spaces?all_users=true'],
		['an admin who does not', false, 'GET /api/v1/spaces']
	])('asks %s for the spaces of that reach', async (_, all, asked) => {
		signIn('admin');
		scope.set(all);
		const api = serve();
		await loadRuleLookup();
		expect(calls(api)).toContain(asked);
		scope.set(false);
	});

	it('leaves them out, and asks for neither, for who may not, a neighbour right aside', async () => {
		signIn('user', { roles: ['manage:system', 'manage:fields_create'] });
		const api = serve();
		const lookup = await loadRuleLookup();
		expect(lookup.mailboxes).toEqual([]);
		expect(lookup.folders).toEqual([]);
		const asked = calls(api);
		expect(asked).not.toContain('GET /api/v1/mailboxes');
		expect(asked).not.toContain('GET /api/v1/intake-folders');
	});
});
