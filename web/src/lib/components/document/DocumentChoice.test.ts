import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, inTurn, problem } from '#lib/testing/api.ts';
import { listedOf } from '#lib/testing/documents.ts';
import { left } from '#lib/testing/layers.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import DocumentChoice from './DocumentChoice.svelte';

const listed = (id: string, title: string, changes: Parameters<typeof listedOf>[0] = {}) =>
	listedOf({ id, title, original_filename: `${title}.pdf`, ...changes });

beforeEach(() => signIn('user', { id: 'user-1' }));
afterEach(() => session.clear());

describe('DocumentChoice', () => {
	it('offers the newest documents, those that cannot join disabled with why', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents': () => ({
					items: [
						listed('doc-1', 'Grundsteuerbescheid 2026', { page_count: 1 }),
						listed('doc-2', 'scan_0412', { page_count: 2 }),
						listed('doc-3', 'Rechnung', { media_type: 'message/rfc822' })
					],
					next_cursor: null
				})
			})
		);
		const onpick = vi.fn();
		render(DocumentChoice, { open: true, there: ['doc-1'], onpick });
		const user = userEvent.setup();
		const there = await screen.findByRole('radio', { name: /Grundsteuerbescheid 2026/ });
		expect(there).toHaveProperty('disabled', true);
		expect(there.closest('label')?.textContent).toContain(m.pick_blocked_in());
		expect(there.closest('label')?.textContent).toContain(` · ${m.page_edit_pages_one()} ·`);
		const scan = screen.getByRole('radio', { name: /scan_0412/ });
		expect(scan.closest('label')?.textContent).toContain(m.page_edit_pages({ count: '2' }));
		const mail = screen.getByRole('radio', { name: /Rechnung/ });
		expect(mail.closest('label')?.textContent).toContain(m.pick_blocked_mail());
		await user.click(screen.getByRole('radio', { name: /scan_0412/ }));
		await user.click(screen.getByRole('button', { name: m.pick_document_add() }));
		expect(onpick).toHaveBeenCalledWith(expect.objectContaining({ id: 'doc-2' }));
	});

	it('says that the documents did not load, instead of that there are none, and tries again', async () => {
		const fetchMock = fakeApi({
			'GET /api/v1/documents': inTurn(
				() => problem(500, { detail: 'Busy.' }),
				() => ({ items: [listed('doc-1', 'Grundsteuerbescheid 2026')], next_cursor: null })
			),
			'POST /api/v1/documents/search': () => problem(503, { detail: 'Busy.' })
		});
		vi.stubGlobal('fetch', fetchMock);
		render(DocumentChoice, { open: true, there: [], onpick: vi.fn() });
		const user = userEvent.setup();
		expect(await screen.findByRole('alert')).toBeTruthy();
		// Nor does a search that does not answer either find "none".
		await user.type(screen.getByRole('searchbox'), 'Grundsteuer');
		await waitFor(() =>
			expect(calls(fetchMock).some((call) => call.startsWith('POST'))).toBe(true)
		);
		await settled(fetchMock);
		expect(screen.getByRole('alert')).toBeTruthy();
		expect(screen.queryByText(m.pick_document_empty())).toBeNull();
		await user.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('radio', { name: /Grundsteuerbescheid 2026/ })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('does not add a choice the search took out of the list', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents': () => ({
					items: [listed('doc-1', 'Grundsteuerbescheid 2026'), listed('doc-2', 'scan_0412')],
					next_cursor: null
				}),
				// The search does not answer: the newest ones are filtered by their title.
				'POST /api/v1/documents/search': () => problem(503)
			})
		);
		const onpick = vi.fn();
		render(DocumentChoice, { open: true, there: [], onpick });
		const user = userEvent.setup();
		await user.click(await screen.findByRole('radio', { name: /scan_0412/ }));
		const add = screen.getByRole('button', { name: m.pick_document_add() });
		expect(add).toHaveProperty('disabled', false);
		await user.type(screen.getByRole('searchbox'), 'Grundsteuer');
		await waitFor(() => expect(screen.queryByRole('radio', { name: /scan_0412/ })).toBeNull());
		// It stood chosen and is not shown.
		expect(add).toHaveProperty('disabled', true);
		expect(onpick).not.toHaveBeenCalled();
		await user.clear(screen.getByRole('searchbox'));
		await waitFor(() => expect(add).toHaveProperty('disabled', false));
	});

	it('opens again with nothing chosen or sought', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents': () => ({
					items: [listed('doc-2', 'scan_0412')],
					next_cursor: null
				})
			})
		);
		const props = { there: [], onpick: vi.fn() };
		const view = render(DocumentChoice, { open: true, ...props });
		const user = userEvent.setup();
		await user.click(await screen.findByRole('radio', { name: /scan_0412/ }));
		await user.type(screen.getByRole('searchbox'), 'x');
		await view.rerender({ open: false, ...props });
		await left('dialog');
		await view.rerender({ open: true, ...props });
		const scan = await screen.findByRole('radio', { name: /scan_0412/ });
		expect(scan).toHaveProperty('checked', false);
		expect(screen.getByRole('searchbox')).toHaveProperty('value', '');
		expect(screen.getByRole('button', { name: m.pick_document_add() })).toHaveProperty(
			'disabled',
			true
		);
	});
});
