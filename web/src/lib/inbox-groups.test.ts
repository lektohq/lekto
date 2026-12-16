import { describe, expect, it } from 'vitest';
import { documentsOnce, firstEntries, groupTone, sections, waitsFor } from '#lib/inbox-groups.ts';
import { reasonText } from '#lib/reasons.ts';
import { inboxItem, openCheck, openNode } from '#lib/testing/documents.ts';

const FIELD = 'field:01a168c2-d0cc-73f9-b6a1-5c0e58e82940';
const LOOKUP = { fields: [{ id: FIELD.slice('field:'.length), name: 'Betrag' }] } as never;

describe('the groups of the inbox', () => {
	it('looks red, new, processing or yellow', () => {
		expect(groupTone('intervene')).toBe('intervene');
		expect(groupTone('new')).toBe('new');
		expect(groupTone('processing')).toBe('processing');
		expect(groupTone('document_type')).toBe('review');
		expect(groupTone('other')).toBe('review');
	});

	it('cuts the list into its groups as listed, and names each document once', () => {
		const items = [
			inboxItem('review', { id: 'a' }, { group: 'contact' }),
			inboxItem('review', { id: 'b' }, { group: 'contact' }),
			inboxItem('review', { id: 'a' }, { group: 'document_type' }),
			inboxItem('new', { id: 'c' })
		];
		expect(sections(items).map((section) => [section.group, section.items.length])).toEqual([
			['contact', 2],
			['document_type', 1],
			['new', 1]
		]);
		expect(documentsOnce(items)).toEqual(['a', 'b', 'c']);
		// Page by page, a document named on an earlier page is not named again.
		const seen = new Set<string>();
		const pages = [items.slice(0, 2), items.slice(2)].map((page) =>
			firstEntries(page, seen).map((item) => item.document.id)
		);
		expect(pages).toEqual([['a', 'b'], ['c']]);
	});

	it('says what an entry waits for without the field its title names, by the question each check asks', () => {
		const open = [
			openNode('judge', 'contact; amount', [
				openCheck('contact', 'contact', 'nur ein Signal nennt „Muster Bank“'),
				openCheck(FIELD, 'fields', 'nicht im Text')
			]),
			openNode('ocr', 'kein PDF/A')
		];
		const asked = (group: Parameters<typeof groupTone>[0]) =>
			waitsFor(inboxItem('review', {}, { open, group }), LOOKUP);
		expect(asked('contact')).toBe('Nur ein Signal nennt „Muster Bank“');
		expect(asked('fields')).toBe('Betrag: nicht im Text');
		expect(asked('other')).toBe('kein PDF/A');
		// A question none of its checks names falls back to the first open node.
		expect(asked('topic')).toBe('contact; amount');
		// Under other the node speaks, also where a check asks it (the tags of an import).
		const imported = [openNode('judge', 'tags', [openCheck('tags', 'other', 'aus dem Import')])];
		expect(waitsFor(inboxItem('review', {}, { open: imported, group: 'other' }), LOOKUP)).toBe(
			'tags'
		);
	});

	it('says why a rule asked for a review outside processing, of a green document too', () => {
		const review = {
			reason: { code: 'text' as const, params: { text: 'Kündigungsfrist endet' }, rule: 'Frist' },
			rule_id: 'r1',
			version: 3,
			since: '2027-03-17T06:00:00Z',
			by_resubmission: false
		};
		const green = inboxItem('review', { lane: 'green', reviews: [review] }, { group: 'review' });
		// As a yellow one's: with the rule that asked.
		expect(waitsFor(green, LOOKUP)).toBe(reasonText(review.reason));
	});

	it('names the reviews of rules only under the group of reviews', () => {
		const review = {
			reason: { code: 'text' as const, params: { text: 'Kündigungsfrist endet' }, rule: 'Frist' },
			rule_id: 'r1',
			version: 3,
			since: '2027-03-17T06:00:00Z',
			by_resubmission: false
		};
		const open = [
			openNode('judge', 'contact', [
				openCheck('contact', 'contact', 'nur ein Signal nennt „Muster Bank“')
			])
		];
		const item = (group: Parameters<typeof groupTone>[0]) =>
			inboxItem('review', { reviews: [review] }, { open, group });
		expect(waitsFor(item('contact'), LOOKUP)).toBe('Nur ein Signal nennt „Muster Bank“');
		expect(waitsFor(item('review'), LOOKUP)).toBe(reasonText(review.reason));
	});
});
