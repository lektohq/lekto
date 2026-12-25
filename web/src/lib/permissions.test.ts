// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it } from 'vitest';
import {
	canApplyRule,
	canChange,
	canChangeRule,
	canChooseMembers,
	canEdit,
	canListAllUsers,
	canLeaveSpace,
	canDescribeSpace,
	canEditPages,
	canManageSpace,
	canManageWebhook,
	canReplaceFile,
	canRestore,
	editableSpaces,
	handOverTargets
} from './permissions.ts';
import { documentOf, trashOf } from '#lib/testing/documents.ts';

const me = { id: 'u1', role: 'user' as const };
const other = { id: 'u2', role: 'user' as const };
const admin = { id: 'u3', role: 'admin' as const };

describe('document rights', () => {
	it('lets an editor (and an admin, whose access is edit) do everything', () => {
		expect(canEdit({ access: 'edit' }, me)).toBe(true);
		expect(canEdit({ access: 'edit' }, admin)).toBe(true);
	});

	it('lets a reader only read', () => {
		expect(canEdit({ access: 'read' }, me)).toBe(false);
	});

	it('offers nothing without a user', () => {
		expect(canEdit({ access: 'edit' }, null)).toBe(false);
	});

	it('changes a document in use and restores one from the trash, never the other way round', () => {
		const inUse = documentOf();
		const trashed = documentOf({ trash: trashOf() });
		expect([canChange(inUse, me), canRestore(inUse, me)]).toEqual([true, false]);
		expect([canChange(trashed, me), canRestore(trashed, me)]).toEqual([false, true]);
		const read = documentOf({ access: 'read', trash: trashOf() });
		expect(canRestore(read, me)).toBe(false);
	});
});

describe('the file of a document', () => {
	const file = {
		access: 'edit' as const,
		trash: null,
		media_type: 'application/pdf',
		processing: { status: 'completed' as const },
		page_count: 2
	};

	it('takes a new version from an editor while it rests, unless it is a mail', () => {
		expect(canReplaceFile(file, me)).toBe(true);
		expect(canReplaceFile({ ...file, media_type: 'message/rfc822' }, me)).toBe(false);
		expect(canReplaceFile({ ...file, processing: { status: 'processing' } }, me)).toBe(false);
		expect(canReplaceFile({ ...file, access: 'read' }, me)).toBe(false);
		expect(canReplaceFile({ ...file, trash: trashOf() }, me)).toBe(false);
		expect(canReplaceFile(file, null)).toBe(false);
	});

	it('has its pages edited where it takes a new version and its pages are there', () => {
		expect(canEditPages(file, me)).toBe(true);
		expect(canEditPages({ ...file, page_count: null }, me)).toBe(false);
		expect(canEditPages({ ...file, media_type: 'message/rfc822' }, me)).toBe(false);
		expect(canEditPages({ ...file, processing: { status: 'processing' } }, me)).toBe(false);
	});
});

// As the API lists them for u1: their personal space, a space they edit, one they read, and
// u2's personal space, which u2 shared with them to read.
const spaces = [
	{ id: 'mine', role: 'edit' as const, personal_of: 'u1' },
	{ id: 'house', role: 'edit' as const, personal_of: null },
	{ id: 'tax', role: 'read' as const, personal_of: null },
	{ id: 'erika', role: 'read' as const, personal_of: 'u2' }
];
const ids = (list: readonly { id: string }[]) => list.map((space) => space.id);

describe('spaces', () => {
	it('files into the spaces the caller edits, another personal one too', () => {
		expect(ids(editableSpaces(spaces))).toEqual(['mine', 'house']);
		// A personal space the caller edits stays theirs to file into, as an admin's every space.
		const edited = spaces.map((space) => ({ ...space, role: 'edit' as const }));
		expect(ids(editableSpaces(edited))).toEqual(['mine', 'house', 'tax', 'erika']);
		expect(ids(editableSpaces(edited))).toEqual(['mine', 'house', 'tax', 'erika']);
	});

	it('lets a member leave a space, not the user of a personal one nor its last editor', () => {
		const members = (...list: [string, 'read' | 'edit'][]) =>
			list.map(([user_id, role]) => ({ user_id, role }));
		const house = { ...spaces[1], members: members(['u1', 'edit'], ['u2', 'read']) };
		expect(canLeaveSpace(house, me)).toBe(false); // the last editor
		expect(canLeaveSpace(house, other)).toBe(true); // a reader
		expect(canLeaveSpace({ ...house, members: members(['u1', 'edit'], ['u2', 'edit']) }, me)).toBe(
			true
		);
		const lent = { ...spaces[3], members: members(['u2', 'edit'], ['u1', 'read']) };
		expect(canLeaveSpace(lent, me)).toBe(true);
		expect(canLeaveSpace(lent, other)).toBe(false); // their own personal space
		expect(canLeaveSpace(house, admin)).toBe(false); // no member
	});

	it('hands over to the other active users, into their personal spaces', () => {
		const users = [
			{ id: 'u1', personal_space_id: 'mine', active: true },
			{ id: 'u2', personal_space_id: 'erika', active: true },
			{ id: 'u4', personal_space_id: 'gone', active: false },
			{ id: 'u5', personal_space_id: null, active: true }
		];
		expect(ids(handOverTargets(users, me))).toEqual(['u2']);
		expect(ids(handOverTargets(users, other))).toEqual(['u1']);
	});

	it('lets editors rename and delete a shared space, nobody a personal one', () => {
		expect(canManageSpace(spaces[1], me)).toBe(true);
		expect(canManageSpace(spaces[2], me)).toBe(false);
		expect(canManageSpace(spaces[0], me)).toBe(false);
		expect(canManageSpace(spaces[1], null)).toBe(false);
	});

	it('lets editors describe a space; a personal one only its user and admins', () => {
		expect(canDescribeSpace(spaces[0], me)).toBe(true);
		expect(canDescribeSpace(spaces[1], me)).toBe(true);
		expect(canDescribeSpace(spaces[2], me)).toBe(false);
		expect(canDescribeSpace(spaces[1], null)).toBe(false);
		// Who edits another's personal space along is not offered its editor.
		const lent = { ...spaces[3], role: 'edit' as const };
		expect(canDescribeSpace(lent, me)).toBe(false);
		expect(canDescribeSpace(lent, other)).toBe(true);
		expect(canDescribeSpace(lent, admin)).toBe(true);
	});

	it('lets editors choose members; of a personal space its user and admins', () => {
		expect(canChooseMembers(spaces[1], me)).toBe(true);
		expect(canChooseMembers(spaces[2], me)).toBe(false);
		expect(canChooseMembers(spaces[0], me)).toBe(true);
		expect(canChooseMembers({ ...spaces[0], role: 'edit' }, other)).toBe(false);
		expect(canChooseMembers({ ...spaces[0], role: 'edit' }, admin)).toBe(true);
		expect(canChooseMembers(spaces[0], null)).toBe(false);
	});
});

describe('webhooks, lists', () => {
	it('lets the owner and admins manage a webhook', () => {
		const webhook = { owner_id: 'u1' };
		expect(canManageWebhook(webhook, me)).toBe(true);
		expect(canManageWebhook(webhook, admin)).toBe(true);
		expect(canManageWebhook(webhook, other)).toBe(false);
		expect(canManageWebhook(webhook, null)).toBe(false);
	});

	it('lets only admins list every user', () => {
		expect(canListAllUsers(admin)).toBe(true);
		expect(canListAllUsers(me)).toBe(false);
		expect(canListAllUsers(null)).toBe(false);
	});
});

describe('rules', () => {
	const house = { scope: 'space' as const, space_id: 'house' };
	const tax = { scope: 'space' as const, space_id: 'tax' };
	const global = { scope: 'global' as const, space_id: null };

	it('lets the editors of its space change a space rule, admins any rule', () => {
		expect(canChangeRule(house, me, spaces)).toBe(true);
		expect(canChangeRule(tax, me, spaces)).toBe(false);
		expect(canChangeRule(global, me, spaces)).toBe(false);
		expect(canChangeRule(global, admin, [])).toBe(true);
		expect(canChangeRule(house, null, spaces)).toBe(false);
		// The rule of a title pattern follows its document type: nobody changes it here.
		const pattern = { ...global, managed_by_document_type_id: 'type' };
		expect(canChangeRule(pattern, admin, [])).toBe(false);
	});

	it('lets anyone apply a global rule, a space rule its editors and admins', () => {
		expect(canApplyRule(global, other, [])).toBe(true);
		expect(canApplyRule(house, me, spaces)).toBe(true);
		expect(canApplyRule(tax, me, spaces)).toBe(false);
		expect(canApplyRule(tax, admin, [])).toBe(true);
		expect(canApplyRule(global, null, [])).toBe(false);
		// A rule that asks a webhook has no dry run.
		const asking = { ...global, actions: [{ type: 'ask_webhook' as const }] };
		expect(canApplyRule(asking, admin, [])).toBe(false);
		expect(canApplyRule({ ...global, actions: [{ type: 'add_tags' as const }] }, me, [])).toBe(
			true
		);
	});
});
