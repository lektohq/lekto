import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { MAX_MERGED, mergeBlock, mergeBlocked, type Candidate } from './merge.ts';

const document = (changes: Partial<Candidate> = {}): Candidate =>
	({
		id: 'doc-1',
		title: 'Grundsteuerbescheid 2026',
		original_filename: 'bescheid.pdf',
		media_type: 'application/pdf',
		access: 'edit',
		processing: { status: 'completed' },
		page_count: 3,
		trash: null,
		created_at: '2026-11-08T09:12:00Z',
		...changes
	}) as Candidate;
const me = { id: 'u1', role: 'user' as const };

describe('merge', () => {
	it('says why a document cannot join the stack', () => {
		expect(mergeBlock(document(), me)).toBeNull();
		expect(mergeBlock(document(), me, ['doc-1'])).toBe(m.pick_blocked_in());
		expect(mergeBlock(document({ media_type: 'message/rfc822' }), me)).toBe(m.pick_blocked_mail());
		expect(
			mergeBlock(document({ processing: { status: 'processing' } as Candidate['processing'] }), me)
		).toBe(m.pick_blocked_processing());
		expect(mergeBlock(document({ access: 'read' }), me)).toBe(m.pick_blocked_rights());
		expect(mergeBlock(document({ page_count: null }), me)).toBe(m.pick_blocked_pages());
		const trash = { reason: 'deleted' } as unknown as Candidate['trash'];
		expect(mergeBlock(document({ trash }), me)).toBe(m.pick_blocked_rights());
		expect(mergeBlock(document(), null)).toBe(m.pick_blocked_rights());
	});

	it('says why the chosen documents cannot be merged', () => {
		const scan = document({ id: 'doc-2', title: 'scan_0412' });
		expect(mergeBlocked([document(), scan], 2, false, me)).toBeNull();
		expect(mergeBlocked([document()], 1, false, me)).toBe(m.bulk_merge_two());
		expect(mergeBlocked([], 40, true, me)).toBe(m.bulk_merge_single());
		// The document itself and as many others as one merge takes.
		expect(mergeBlocked([document(), scan], MAX_MERGED + 1, false, me)).toBeNull();
		expect(mergeBlocked([], MAX_MERGED + 2, false, me)).toBe(
			m.bulk_merge_many({ count: String(MAX_MERGED + 1) })
		);
		expect(mergeBlocked([document(), { ...scan, access: 'read' }], 2, false, me)).toBe(
			m.bulk_merge_blocked({ title: 'scan_0412', reason: m.pick_blocked_rights() })
		);
	});
});
