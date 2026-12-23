import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { signIn } from '#lib/testing/session.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import {
	newReaders,
	onlySpace,
	suggestedSpace,
	suggestionText,
	unseenBy,
	unseenHere,
	unseenText
} from '#lib/space-suggestion.ts';
import { lookupOf } from '#lib/testing/master-data.ts';

type OpenNode = components['schemas']['OpenNodeOut'];

const member = (user_id: string, username: string, role: 'read' | 'edit' = 'edit') => ({
	user_id,
	username,
	role,
	active: true
});
const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	spaces: [
		{
			id: 'mine',
			name: 'Personal',
			personal_of: 'u1',
			role: 'edit',
			members: [member('u1', 'john')]
		},
		{
			id: 'house',
			name: 'Haushalt',
			personal_of: null,
			role: 'edit',
			members: [member('u1', 'john'), member('u2', 'erika', 'read'), member('u3', 'jane')]
		}
	],
	users: [
		{ id: 'u1', username: 'john', role: 'user', personal_space_id: 'mine' },
		{ id: 'u2', username: 'erika', role: 'user', personal_space_id: 'erikas' }
	]
});

const me = { id: 'u1' };

const node = (fields: { field: string; suggestion?: unknown; unseen_by?: string[] }[]) =>
	({ node: 'judge', outcome: 'uncertain', reason: null, fields }) as unknown as OpenNode;

describe('the suggested space', () => {
	beforeEach(() => signIn());
	afterEach(() => session.clear());

	it('is the first open space check with a suggestion', () => {
		expect(suggestedSpace([node([{ field: 'contact', suggestion: 'c1' }])])).toBeNull();
		expect(suggestedSpace([node([{ field: 'space', suggestion: null }])])).toBeNull();
		expect(
			suggestedSpace([
				node([{ field: 'contact' }]),
				node([{ field: 'space', suggestion: 'house' }])
			])
		).toBe('house');
		// A later node's suggestion counts where the first space check has none.
		expect(
			suggestedSpace([
				node([{ field: 'space', suggestion: null }]),
				node([{ field: 'space', suggestion: 'house' }])
			])
		).toBe('house');
		expect(onlySpace([node([{ field: 'space', suggestion: 'house' }])])).toBe(true);
		expect(onlySpace([node([{ field: 'space' }, { field: 'contact' }])])).toBe(false);
		expect(onlySpace([])).toBe(false);
		// A failed node (no fields) is the point to show, not the suggestion beside it.
		const failed = { node: 'ocr', outcome: 'failed', reason: 'broken', fields: [] };
		expect(onlySpace([failed as unknown as OpenNode, node([{ field: 'space' }])])).toBe(false);
	});

	it('does not name a space the caller cannot see', () => {
		expect(suggestionText('elsewhere', 'mine', lookup, me)).toBe(
			m.space_suggestion({ space: m.space_unseen() })
		);
		expect(suggestionText('elsewhere', 'mine', lookup, me)).not.toContain('elsewhere');
	});

	it('names who sees the document there anew', () => {
		expect(newReaders('house', 'mine', lookup)).toEqual(['erika', 'jane']);
		// Another user's personal space the caller is no member of: that user.
		expect(newReaders('erikas', 'mine', lookup)).toEqual(['erika']);
		expect(newReaders('elsewhere', 'mine', lookup)).toEqual([]);
		expect(newReaders('house', 'mine', null)).toEqual([]);
	});

	it('leaves out a deactivated member, who sees nothing there', () => {
		const sleeping = lookupOf({
			spaces: [
				{
					id: 'mine',
					name: 'Personal',
					personal_of: 'u1',
					role: 'edit',
					members: [member('u1', 'john')]
				},
				{
					id: 'house',
					name: 'Haushalt',
					personal_of: null,
					role: 'edit',
					members: [
						member('u1', 'john'),
						member('u2', 'erika', 'read'),
						{ ...member('u3', 'jane'), active: false }
					]
				}
			],
			users: [{ id: 'u1', username: 'john', role: 'user', personal_space_id: 'mine' }]
		});
		expect(newReaders('house', 'mine', sleeping)).toEqual(['erika']);
		expect(suggestionText('house', 'mine', sleeping, me)).toBe(
			m.space_suggestion_for({ space: 'Haushalt', names: 'erika' })
		);
	});

	it('reads as a suggestion with the new readers', () => {
		expect(suggestionText('house', 'mine', lookup, me)).toBe(
			m.space_suggestion_for({ space: 'Haushalt', names: formatList(['erika', 'jane']) })
		);
		expect(suggestionText('mine', 'house', lookup, me)).toBe(
			m.space_suggestion({ space: m.space_personal() })
		);
	});

	it('reads a suggested personal space of another user as a hand-over', () => {
		expect(suggestionText('erikas', 'mine', lookup, me)).toBe(
			m.space_suggestion_hand_over({ name: 'erika' })
		);
		expect(suggestionText('erikas', 'house', lookup, me)).toBe(
			m.space_suggestion_hand_over({ name: 'erika' })
		);
	});

	it('names those the document names who would not see it there', () => {
		const open = [node([{ field: 'space', suggestion: null, unseen_by: ['u2', 'u9'] }])];
		expect(unseenBy(open)).toEqual(['u2', 'u9']);
		expect(unseenBy([node([{ field: 'space' }])])).toEqual([]);
		// Of two open checks the one that says where the document goes.
		const other = node([{ field: 'space', suggestion: 'house', unseen_by: ['u9'] }]);
		expect(unseenBy([...open, other])).toEqual(['u9']);
		expect(unseenText(['u2'], lookup)).toBe(m.space_named_unseen({ names: 'erika' }));
		// Someone the caller cannot tell stays unnamed.
		expect(unseenText(['u2', 'u9'], lookup)).toBe(
			m.space_named_unseen({ names: formatList(['erika', m.space_named_someone()]) })
		);
		expect(unseenText([], lookup)).toBe('');
	});

	it('warns on a settled space check too, for those still no member', () => {
		const judge = (outcome: string, unseen_by: string[]) =>
			[
				{
					node: 'judge',
					fields: [{ field: 'space', outcome, unseen_by }]
				}
			] as never;
		expect(unseenHere(judge('ok', ['u2', 'u9']), 'mine', lookup)).toEqual(['u2', 'u9']);
		// Erika reads Haushalt: there she sees it.
		expect(unseenHere(judge('ok', ['u2']), 'house', lookup)).toEqual([]);
		// An open check is the form's own warning.
		expect(unseenHere(judge('uncertain', ['u2']), 'mine', lookup)).toEqual([]);
		expect(unseenHere([], 'mine', lookup)).toEqual([]);
	});
});
