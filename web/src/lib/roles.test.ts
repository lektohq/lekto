import { describe, expect, it } from 'vitest';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { ROLE_RIGHTS } from '#lib/token-rights.ts';
import {
	levelOf,
	roleChanges,
	roleNames,
	roleSummary,
	withLevel,
	withOperation,
	type Role
} from './roles.ts';

describe('levelOf', () => {
	it('reads maintaining over creating', () => {
		expect(levelOf([], 'contacts')).toBe('none');
		expect(levelOf(['manage:contacts_create'], 'contacts')).toBe('create');
		expect(levelOf(['manage:contacts_create', 'manage:contacts'], 'contacts')).toBe('maintain');
		expect(levelOf(['manage:tags'], 'contacts')).toBe('none');
	});
});

describe('withLevel', () => {
	it('gives one right per kind, maintaining alone, in the order of the role rights', () => {
		expect(withLevel(['manage:intake'], 'contacts', 'maintain')).toEqual([
			'manage:contacts',
			'manage:intake'
		]);
		expect(withLevel(['manage:contacts'], 'contacts', 'create')).toEqual([
			'manage:contacts_create'
		]);
		expect(withLevel(['manage:contacts', 'manage:tags'], 'contacts', 'none')).toEqual([
			'manage:tags'
		]);
	});

	it('drops the right to create when the level is none or maintain', () => {
		expect(withLevel(['manage:tags_create'], 'tags', 'none')).toEqual([]);
		expect(withLevel(['manage:contacts_create', 'manage:intake'], 'contacts', 'none')).toEqual([
			'manage:intake'
		]);
		expect(withLevel(['manage:tags_create'], 'tags', 'maintain')).toEqual(['manage:tags']);
	});
});

describe('withOperation', () => {
	it('switches one right on and off', () => {
		expect(withOperation(['manage:fields'], 'manage:system', true)).toEqual([
			'manage:fields',
			'manage:system'
		]);
		expect(withOperation(['manage:system'], 'manage:system', false)).toEqual([]);
	});
});

describe('roleChanges', () => {
	const before: Role = {
		id: 'r1',
		name: 'Intake',
		rights: ['manage:contacts_create', 'manage:intake'],
		members: ['jane', 'john'],
		created_at: '2026-12-01T09:00:00Z'
	};

	it('is the new name alone, whatever others made of the rest meanwhile', () => {
		const now = { ...before, name: 'Old', rights: [], members: ['jane'] };
		expect(roleChanges(before, { ...before, name: 'New' }, now)).toEqual({ name: 'New' });
	});

	it('is nothing where the same is chosen in another order', () => {
		const after = {
			name: before.name,
			rights: before.rights.toReversed(),
			members: before.members.toReversed()
		};
		expect(roleChanges(before, after, before)).toEqual({});
	});

	it('gives a member taken away meanwhile nothing back as another is added', () => {
		const after = { ...before, members: [...before.members, 'max'] };
		expect(roleChanges(before, after, { ...before, members: ['jane'] })).toEqual({
			members: ['jane', 'max']
		});
	});

	it('gives a right taken away meanwhile nothing back, and each kind one right', () => {
		const after = { ...before, rights: withLevel(before.rights, 'tags', 'create') };
		const now: Role = { ...before, rights: ['manage:contacts_create', 'manage:tags'] };
		expect(roleChanges(before, after, now)).toEqual({
			rights: ['manage:contacts_create', 'manage:tags']
		});
	});
});

describe('roleSummary', () => {
	it('says in words what each right gives', () => {
		const lines = ROLE_RIGHTS.map((right) => [right, roleSummary([right])]);
		expect(Object.fromEntries(lines)).toEqual({
			'manage:contacts_create': 'Create contacts',
			'manage:contacts': 'Maintain contacts',
			'manage:document_types_create': 'Create types',
			'manage:document_types': 'Maintain types',
			'manage:tags_create': 'Create tags',
			'manage:tags': 'Maintain tags',
			'manage:fields_create': 'Create fields',
			'manage:fields': 'Maintain fields',
			'manage:intake': 'Intake',
			'manage:system': 'System',
			'manage:private_webhooks': 'Private webhook targets'
		});
	});

	it('names the kinds by level, then the operation', () => {
		expect(
			roleSummary([
				'manage:contacts',
				'manage:document_types',
				'manage:fields_create',
				'manage:intake'
			])
		).toBe(
			[
				m.role_summary_maintain({
					kinds: formatList([m.role_word_contacts(), m.role_word_document_types()])
				}),
				m.role_summary_create({ kinds: m.role_word_fields() }),
				m.role_op_intake()
			].join(' · ')
		);
	});

	it('says so when a role gives nothing', () => {
		expect(roleSummary([])).toBe(m.role_no_rights());
	});
});

describe('roleNames', () => {
	it('names the roles in their order, leaving out an unknown one', () => {
		const role = (id: string, name: string): Role => ({
			id,
			name,
			rights: [],
			members: [],
			created_at: '2026-12-01T09:00:00Z'
		});
		expect(roleNames([role('a', 'Intake'), role('b', 'Master data')], ['b', 'x', 'a'])).toEqual([
			'Intake',
			'Master data'
		]);
	});
});
