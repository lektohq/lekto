import { describe, expect, it } from 'vitest';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { levelOf, roleNames, roleSummary, withLevel, withOperation, type Role } from './roles.ts';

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

describe('roleSummary', () => {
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
