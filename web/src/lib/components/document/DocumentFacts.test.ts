import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { factsOf, foundOf } from '#lib/testing/facts.ts';
import DocumentFacts from './DocumentFacts.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

describe('DocumentFacts', () => {
	it('shows origin and relations of a document without text', async () => {
		// Neither hangs on the text.
		const api = fakeApi({
			'GET /api/v1/documents/d1/series': () => null,
			'GET /api/v1/documents/d1/relations': () => ({
				refers_to: [],
				referred_by: [
					{
						document: {
							id: 'd2',
							title: 'Mahnung',
							document_type_id: null,
							contact_id: null,
							document_date: null,
							in_trash: false,
							hidden: false
						},
						origin: 'person',
						state: 'set',
						evidence: null,
						created_at: '2026-11-20T10:00:00Z',
						decided_at: '2026-11-20T10:00:00Z',
						changeable: true
					}
				],
				suggested: [],
				editable: true
			}),
			'GET /api/v1/documents/d1/origin': () => ({ mail: null, folder: null })
		});
		vi.stubGlobal('fetch', api);
		render(DocumentFacts, {
			facts: null,
			documentId: 'd1',
			mail: true,
			onmark: vi.fn(),
			onshowcode: vi.fn(),
			onchanged: vi.fn()
		});
		expect(screen.getByText(m.facts_pending())).toBeTruthy();
		expect(await screen.findByText('Mahnung')).toBeTruthy();
		expect(screen.getByRole('heading', { name: m.relations_title() })).toBeTruthy();
		expect(calls(api)).toContain('GET /api/v1/documents/d1/origin');
	});

	it('counts what it shows in its head, without a switch too', () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/d1/series': () => null,
				'GET /api/v1/documents/d1/relations': () => ({
					refers_to: [],
					referred_by: [],
					suggested: [],
					editable: false
				})
			})
		);
		render(DocumentFacts, {
			facts: factsOf({ identifiers: [foundOf('email_address', 'rechnung@stadtwerke.example')] }),
			documentId: 'd1',
			onmark: vi.fn(),
			onshowcode: vi.fn(),
			onchanged: vi.fn()
		});
		expect(screen.getByText(m.facts_chip_unknown_one())).toBeTruthy();
	});
});
