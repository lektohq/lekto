import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { listedOf } from '#lib/testing/documents.ts';
import DocumentCard from './DocumentCard.svelte';
import DocumentRow from './DocumentRow.svelte';
import InboxMark from './InboxMark.svelte';
import { lookupOf, memberOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import { sized, tooltipOf } from '#lib/testing/tooltip.ts';

type Listed = components['schemas']['ListedDocument'];

function listed(changes: Partial<Listed> = {}): Listed {
	return listedOf({ lane: 'yellow', in_inbox: true, ...changes });
}

describe('the archive', () => {
	it('shows no lane and no progress on a card, but that the document is in the inbox', () => {
		const { container } = render(DocumentCard, { document: listed(), lookup: null });
		expect(container.querySelector('[data-lane]')).toBeNull();
		// To the document, as opened from the inbox.
		const mark = screen.getByRole('link', { name: m.in_inbox() });
		expect(mark.getAttribute('href')).toBe('/ui/documents/doc-1?from=inbox');
		// A badge on the card's corner, beside the card, not inside it.
		const card = screen.getByRole('link', { name: /Stromrechnung/ }).parentElement!;
		expect(card.contains(mark)).toBe(false);
		expect(card.parentElement!.contains(mark)).toBe(true);
		expect(screen.getByRole('link', { name: /Stromrechnung/ }).getAttribute('href')).toBe(
			'/ui/documents/doc-1'
		);
	});

	it('names its link by the title first, then contact, type and date', () => {
		render(DocumentCard, { document: listed({ page_count: 3 }), lookup: null });
		const link = screen.getByRole('link', { name: /Stromrechnung/ });
		const name = link.getAttribute('aria-labelledby')!.split(' ');
		const said = name.map((id) => document.getElementById(id)?.textContent?.trim());
		expect(said[0]).toBe(listed().title);
		expect(said[1]).toBe(m.doc_no_contact());
		expect(said.join(' ')).not.toContain(m.doc_pages_short({ count: '3' }));
	});

	it('describes its link by the states, the space, the tags, the fields and the pages it shows', () => {
		signIn('admin', { id: 'admin' });
		const lookup = lookupOf({
			tags: [
				{ id: 't1', name: 'zu bezahlen', path: ['zu bezahlen'], scope: 'document', shown: true }
			],
			spaces: [{ id: 's9', name: 'Buchhaltung' }]
		});
		render(DocumentCard, {
			document: listed({
				space_id: 's9',
				resubmission: { day: '2026-10-01', note: null, set_at: '2026-09-01T08:00:00Z' } as never,
				retention: { until: '2026-01-01' } as never,
				hidden: { since: '2026-01-08T09:00:00Z', by: null, rule_id: null, rule_version: null },
				tag_ids: ['t1'],
				page_count: 3
			}),
			lookup,
			fields: [{ kind: 'value', name: 'Rechnungsnummer', text: '12345', due: null }],
			children: createRawSnippet(() => ({ render: () => '<span>found here</span>' }))
		});
		const link = screen.getByRole('link', { name: /Stromrechnung/ });
		const said = (link.getAttribute('aria-describedby') ?? '')
			.split(' ')
			.map((id) => document.getElementById(id)?.textContent?.trim() ?? `nothing at ${id}`);
		const text = said.join(' ');
		for (const part of [
			m.resubmission_on_due({ day: formatDate('2026-10-01') }),
			m.state_expired(),
			m.state_hidden(),
			'Buchhaltung',
			'zu bezahlen',
			'12345',
			'found here',
			m.doc_pages_short({ count: '3' })
		]) {
			expect(text).toContain(part);
		}
		// The states come first, and every id names something on the card.
		expect(said[0]).toContain(m.state_hidden());
		expect(text).not.toContain('nothing at');
	});

	it('shows three tags and counts the rest, whose names a tooltip gives', async () => {
		const names = ['Auto', 'Bank', 'Haus', 'Kind', 'Verein'];
		const lookup = lookupOf({
			tags: names.map((name) => ({
				id: name,
				name,
				path: [name],
				scope: 'document',
				shown: true
			}))
		});
		render(DocumentCard, { document: listed({ tag_ids: names }), lookup });
		expect(names.filter((name) => screen.queryByText(name))).toEqual(['Auto', 'Bank', 'Haus']);
		expect(await tooltipOf(userEvent.setup(), screen.getByText('+2'))).toBe('Kind, Verein');
	});

	it('shows no progress of a document in processing', () => {
		render(DocumentCard, { document: listed({ lane: null }), lookup: null });
		expect(screen.queryByRole('progressbar')).toBeNull();
		expect(screen.getByRole('link', { name: m.in_inbox() }).getAttribute('href')).toBe(
			'/ui/documents/doc-1?from=inbox'
		);
	});

	it('says nothing of the inbox for a document that left it', () => {
		render(DocumentCard, { document: listed({ in_inbox: false, lane: 'green' }), lookup: null });
		expect(screen.queryByRole('link', { name: m.in_inbox() })).toBeNull();
	});

	it('shows the contact in the head, the chips on the first page, then title, type and date', async () => {
		const lookup = lookupOf({
			contacts: [{ id: 'c1', name: 'Stadtwerke Muster', group_ids: ['g1'] }],
			documentTypes: [{ id: 'k1', name: 'Rechnung', group_ids: [], icon: 'receipt' }],
			tags: [
				{ id: 't1', name: 'zu bezahlen', path: ['zu bezahlen'], scope: 'document', shown: true },
				{ id: 'g1', name: 'Versorger', path: ['Versorger'], scope: 'contact', shown: true }
			],
			fields: [],
			spaces: [],
			users: []
		});
		const { container } = render(DocumentCard, {
			document: listed({
				contact_id: 'c1',
				document_type_id: 'k1',
				tag_ids: ['t1'],
				document_date: '2026-10-01',
				page_count: 2
			}),
			lookup
		});
		const link = screen.getByRole('link', { name: /Stromrechnung/ });
		const [head, page, text] = [...link.children];
		const contact = within(head as HTMLElement).getByText('Stadtwerke Muster');
		// Cut off in a narrow card, the contact shows in full as the app's tooltip.
		expect(head.hasAttribute('title')).toBe(false);
		sized(contact, 400, 120);
		expect(await tooltipOf(userEvent.setup(), contact)).toBe('Stadtwerke Muster');
		// Only the page count stands on the page, as glass; the tag and the contact's group stand
		// below the title (web/DESIGN.md, "Document card").
		const count = within(page as HTMLElement).getByText(m.doc_pages_short({ count: 2 }));
		expect(count.classList.contains('mark-glass')).toBe(true);
		expect(within(page as HTMLElement).queryByText('zu bezahlen')).toBeNull();
		expect(within(text as HTMLElement).getByText('zu bezahlen')).toBeTruthy();
		expect(within(text as HTMLElement).getByText('Versorger')).toBeTruthy();
		expect(text.textContent).toContain('Stromrechnung');
		expect(text.textContent).toContain('Rechnung');
		expect(text.textContent).toContain(formatDate('2026-10-01'));
		expect(container.querySelector('[data-lane]')).toBeNull();
	});

	it('keeps the head without a contact, so that the first pages stand level', () => {
		render(DocumentCard, { document: listed({ contact_id: null }), lookup: null });
		const link = screen.getByRole('link', { name: /Stromrechnung/ });
		expect(link.children[0].textContent?.trim()).toBe(m.doc_no_contact());
	});

	it.each([
		['its own date', '2026-02-03', '2026-02-03'],
		['the day it came where it has none', null, '2026-03-04']
	])('dates a row by %s', (_, document_date, shown) => {
		const document = listed({ document_date, created_at: '2026-03-04T10:00:00Z' });
		const { container } = render(DocumentRow, { document, lookup: null });
		expect(container.textContent).toContain(formatDate(shown));
	});

	it('names in a row the space of a document an admin is no member of, no other', () => {
		signIn('admin', { id: 'admin' });
		const lookup = lookupOf({
			spaces: [
				{ id: 's9', name: 'Buchhaltung' },
				{ id: 's1', name: 'Haushalt', members: [memberOf('admin')] }
			]
		});
		const foreign = render(DocumentRow, { document: listed({ space_id: 's9' }), lookup });
		expect(screen.getByText('Buchhaltung')).toBeTruthy();
		foreign.unmount();
		render(DocumentRow, { document: listed({ space_id: 's1' }), lookup });
		expect(screen.queryByText('Haushalt')).toBeNull();
	});

	it('shows no lane in a row, and what stands beside its link', () => {
		const aside = createRawSnippet(() => ({ render: () => '<button>beside</button>' }));
		const { container } = render(DocumentRow, {
			document: listed({ lane: null }),
			lookup: null,
			aside
		});
		expect(container.querySelector('[data-lane]')).toBeNull();
		expect(screen.queryByRole('progressbar')).toBeNull();
		const link = screen.getByRole('link', { name: /Stromrechnung/ });
		expect(within(link).queryByRole('button')).toBeNull();
		expect(screen.getByRole('button', { name: 'beside' })).toBeTruthy();
	});

	it('dims only the preview of a hidden document, in a card and a row: its text stays full', () => {
		const hidden = listed({
			hidden: { since: '2026-01-08T09:00:00Z', by: null, rule_id: null, rule_version: null }
		});
		for (const Shown of [DocumentCard, DocumentRow]) {
			const { container, unmount } = render(Shown, { document: hidden, lookup: null });
			expect(container.querySelector('img')?.classList.contains('opacity-60')).toBe(true);
			expect(container.querySelectorAll('.opacity-60')).toHaveLength(1);
			expect(within(container).getByText(m.state_hidden())).toBeTruthy();
			unmount();
			const shown = render(Shown, { document: listed(), lookup: null });
			expect(shown.container.querySelector('.opacity-60')).toBeNull();
			shown.unmount();
		}
	});

	it.each([
		['a card', DocumentCard],
		['a row', DocumentRow]
	])('chooses a document in the selection mode and takes it out again: %s', async (_, Shown) => {
		const onchoose = vi.fn();
		const { rerender } = render(Shown, {
			document: listed(),
			lookup: null,
			chosen: false,
			onchoose
		});
		const box = () =>
			screen.getByRole('checkbox', {
				name: m.bulk_select_document({ title: listed().title })
			}) as HTMLInputElement;
		await userEvent.click(box());
		expect(onchoose).toHaveBeenLastCalledWith(true);
		await rerender({ chosen: true });
		await userEvent.click(box());
		expect(onchoose).toHaveBeenLastCalledWith(false);
	});

	it('leads to the document as opened from the inbox', () => {
		render(InboxMark, { id: 'doc-7' });
		expect(screen.getByRole('link', { name: m.in_inbox() }).getAttribute('href')).toBe(
			'/ui/documents/doc-7?from=inbox'
		);
	});
});
