import { describe, expect, it } from 'vitest';
import { proposalMade, proposerAt } from './proposals.ts';
import { proposalOf, userOf } from '#lib/testing/master-data.ts';

const USERS = [
	userOf({ id: 'u2', display_name: 'Kim Beispiel' }),
	userOf({ id: 'u3', display_name: 'Jo Muster' })
];

describe('proposerAt', () => {
	const proposal = proposalOf({
		documents: [
			{
				document_id: 'd1',
				title: 'Rechnung Nr. 2026-0315',
				proposed_by: 'u2',
				proposed_at: '2026-12-18T09:00:00Z'
			},
			{
				document_id: 'd2',
				title: 'Mahnung Nr. 2026-0420',
				proposed_by: 'u3',
				proposed_at: '2026-12-19T10:00:00Z'
			}
		],
		proposed_by: ['u2', 'u3'],
		proposed_at: '2026-12-18T09:00:00Z'
	});

	it('names who proposed it for that document, and when', () => {
		expect(proposerAt(proposal, 'd1', USERS, 'u3')).toEqual({
			mine: false,
			name: 'Kim Beispiel',
			at: '2026-12-18T09:00:00Z'
		});
		expect(proposerAt(proposal, 'd2', USERS, 'u3')).toEqual({
			mine: true,
			name: 'Jo Muster',
			at: '2026-12-19T10:00:00Z'
		});
	});

	it('falls back to the first who proposed it for a document it does not list', () => {
		expect(proposerAt(proposal, 'd9', USERS, 'u2')).toEqual({
			mine: true,
			name: 'Kim Beispiel',
			at: '2026-12-18T09:00:00Z'
		});
	});
});

describe('proposalMade', () => {
	it('finds the proposal a value was created from, none for a name still open', () => {
		const open = proposalOf();
		const done = proposalOf({ id: 'p2', status: 'done', made_id: 'c1' });
		expect(proposalMade([open, done], 'contact', 'c1')).toBe(done);
		expect(proposalMade([open, done], 'document_type', 'c1')).toBeUndefined();
		// A new name has no value yet, as an open proposal has made nothing.
		expect(proposalMade([open, done], 'contact', null)).toBeUndefined();
	});
});
