import { render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { openBeam } from '#lib/beam.svelte.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText, type Reason } from '#lib/reasons.ts';
import { session } from '#lib/session.svelte.ts';
import { skippedDialog, type Names, type Skipped } from '#lib/skipped-dialog.svelte.ts';
import { listedOf } from '#lib/testing/documents.ts';
import { fieldOf, lookupOf } from '#lib/testing/master-data.ts';
import { calls, fakeApi, held, problem } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { signIn } from '#lib/testing/session.ts';
import BulkSkipped from './BulkSkipped.svelte';

vi.mock('#lib/beam.svelte.ts', async (load) => ({ ...(await load<object>()), openBeam: vi.fn() }));

const reason = (code: Reason['code'], params: Reason['params'] = {}): Reason => ({ code, params });

/** Opens the dialog with `skipped`, as a page that knows `names`. */
function open(skipped: Skipped[], names: Partial<Names> = {}) {
	skippedDialog.show(skipped, { titles: {}, lookup: null, ...names });
	render(BulkSkipped);
}

afterEach(() => {
	skippedDialog.close();
	session.clear();
});

describe('the skipped documents of an action on many', () => {
	it('names each by title with why, and one no longer readable by its reason alone', async () => {
		const api = fakeApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom 2026' })],
				next_cursor: null
			})
		});
		vi.stubGlobal('fetch', api);
		const busy = reason('being_processed', { id: 'd1' });
		const gone = reason('skip_not_available');
		open([
			{ document_id: 'd1', reason: busy },
			{ document_id: 'd2', reason: gone }
		]);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		await within(dialog).findByRole('button', { name: m.beam_open_named({ title: 'Strom 2026' }) });
		expect(dialog.textContent).toContain(reasonText(busy));
		expect(dialog.textContent).toContain(m.bulk_unknown_document());
		expect(dialog.textContent).toContain(reasonText(gone));
	});

	it('names the fields a reason speaks of as the page does', async () => {
		vi.stubGlobal('fetch', fakeApi());
		open(
			[
				{
					document_id: 'd1',
					reason: reason('open_fields', { fields: ['contact', 'field:f1'] })
				}
			],
			{
				titles: { d1: 'Strom 2026' },
				lookup: lookupOf({ fields: [fieldOf({ id: 'f1', name: 'Rechnungsbetrag' })] })
			}
		);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		expect(dialog.textContent).toContain(
			m.reason_open_fields({ fields: formatList([m.field_contact(), 'Rechnungsbetrag']) })
		);
	});

	it('asks for all titles in one request', async () => {
		const ids = ['d1', 'd2', 'd3', 'd4'];
		const api = fakeApi({
			'GET /api/v1/documents': (_request, url) => ({
				items: url.searchParams
					.getAll('ids')
					.map((id) => listedOf({ id, title: `Dokument ${id}` })),
				next_cursor: null
			})
		});
		vi.stubGlobal('fetch', api);
		open(ids.map((id) => ({ document_id: id, reason: reason('being_processed', { id }) })));
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		for (const id of ids)
			await within(dialog).findByRole('button', {
				name: m.beam_open_named({ title: `Dokument ${id}` })
			});
		const asked = calls(api);
		expect(asked).toHaveLength(1);
		// Hidden ones are named too.
		expect(asked[0]).toBe('GET /api/v1/documents?ids=d1&ids=d2&ids=d3&ids=d4&hidden=any&limit=50');
	});

	it('names the first fifty and counts the rest', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/documents': () => ({ items: [], next_cursor: null }) })
		);
		const skipped = Array.from({ length: 52 }, (_, at) => ({
			document_id: `d${at}`,
			reason: reason('skip_not_available')
		}));
		open(skipped);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		expect(within(dialog).getAllByRole('listitem')).toHaveLength(50);
		expect(dialog.textContent).toContain(m.bulk_details_more({ count: '2' }));
	});

	it.each([
		['user', null],
		['admin', 'true']
	] as const)('asks for the titles as far as the action reached: %s', async (role, allUsers) => {
		signIn(role);
		let asked: URL | undefined;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents': (_request, url) => {
					asked = url;
					return { items: [], next_cursor: null };
				}
			})
		);
		const skipped = [{ document_id: 'd1', reason: reason('skip_not_available') }];
		open(skipped);
		await waitFor(() => expect(asked).toBeTruthy());
		expect(asked?.searchParams.get('all_users')).toBe(allUsers);
	});

	/** The dialog of two skipped documents, the titles answered by `titles`. */
	function twoSkipped(titles: () => unknown) {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents': titles }));
		const busy = reason('being_processed', { id: 'd1' });
		const gone = reason('skip_not_available');
		open([
			{ document_id: 'd1', reason: busy },
			{ document_id: 'd2', reason: gone }
		]);
		return { busy, gone };
	}
	const strom = { items: [listedOf({ id: 'd1', title: 'Strom 2026' })], next_cursor: null };

	it('says while the titles load only why, not that a document is not available', async () => {
		const titles = held();
		const { busy, gone } = twoSkipped(titles.route);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		await waitFor(() => expect(titles.asked).toBe(1));
		expect(dialog.textContent).toContain(reasonText(busy));
		expect(dialog.textContent).toContain(reasonText(gone));
		expect(dialog.textContent).not.toContain(m.bulk_unknown_document());
		titles.answer(strom);
		await within(dialog).findByRole('button', { name: m.beam_open_named({ title: 'Strom 2026' }) });
		expect(within(dialog).getAllByText(m.bulk_unknown_document())).toHaveLength(1);
	});

	it('shows in the Beam the document whose title was pressed', async () => {
		open(
			[
				{ document_id: 'd1', reason: reason('no_write_access_to_document', { id: 'd1' }) },
				{ document_id: 'd2', reason: reason('no_write_access_to_document', { id: 'd2' }) }
			],
			{ titles: { d1: 'Werbung', d2: 'Prospekt' } }
		);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		await userEvent.click(
			within(dialog).getByRole('button', { name: m.beam_open_named({ title: 'Prospekt' }) })
		);
		expect(openBeam).toHaveBeenCalledWith(['d1', 'd2'], 'd2', m.bulk_details_title());
	});

	it('says that the titles did not load, with a way to try again', async () => {
		const answers = [() => problem(500), () => strom];
		const { busy } = twoSkipped(() => answers.shift()!());
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		const retry = await within(dialog).findByRole('button', { name: m.retry() });
		expect(dialog.textContent).toContain(reasonText(busy));
		expect(dialog.textContent).not.toContain(m.bulk_unknown_document());
		await userEvent.click(retry);
		await within(dialog).findByRole('button', { name: m.beam_open_named({ title: 'Strom 2026' }) });
		expect(within(dialog).queryByRole('alert')).toBeNull();
		expect(within(dialog).getAllByText(m.bulk_unknown_document())).toHaveLength(1);
	});

	it('names them by the titles the page knows, without asking; one that is gone opens nothing', async () => {
		const api = fakeApi();
		vi.stubGlobal('fetch', api);
		open(
			[
				{ document_id: 'd1', reason: reason('no_write_access_to_document', { id: 'd1' }) },
				{ document_id: 'd2', reason: reason('skip_not_available') }
			],
			{ titles: { d1: 'Werbung', d2: 'Prospekt' } }
		);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		expect(
			within(dialog).getByRole('button', { name: m.beam_open_named({ title: 'Werbung' }) })
		).toBeTruthy();
		expect(within(dialog).getByText('Prospekt')).toBeTruthy();
		expect(
			within(dialog).queryByRole('button', { name: m.beam_open_named({ title: 'Prospekt' }) })
		).toBeNull();
		expect(api).not.toHaveBeenCalled();
	});

	it('asks only for the titles the page did not know, which stand at once', async () => {
		const titles = held();
		const api = fakeApi({ 'GET /api/v1/documents': titles.route });
		vi.stubGlobal('fetch', api);
		// "Gas" went to the trash meanwhile, by another person: the list of documents has it no more.
		open(
			[
				{ document_id: 'd1', reason: reason('being_processed', { id: 'd1' }) },
				{ document_id: 'd2', reason: reason('in_trash', { id: 'd2' }) }
			],
			{ titles: { d2: 'Gas' } }
		);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		within(dialog).getByRole('button', { name: m.beam_open_named({ title: 'Gas' }) });
		await waitFor(() => expect(titles.asked).toBe(1));
		titles.answer(strom);
		await within(dialog).findByRole('button', { name: m.beam_open_named({ title: 'Strom 2026' }) });
		expect(calls(api)).toEqual(['GET /api/v1/documents?ids=d1&hidden=any&limit=50']);
		expect(within(dialog).queryByText(m.bulk_unknown_document())).toBeNull();
	});

	it('closes with its button', async () => {
		open([{ document_id: 'd1', reason: reason('being_processed', { id: 'd1' }) }], {
			titles: { d1: 'Strom 2026' }
		});
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		await userEvent.click(within(dialog).getAllByRole('button', { name: m.close() })[0]);
		await left('dialog');
		expect(skippedDialog.shown).toBeNull();
	});
});
