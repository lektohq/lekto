import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, inTurn, noAnswer, problem } from '#lib/testing/api.ts';
import { acceptedOf } from '#lib/testing/documents.ts';
import { uploads } from '#lib/upload.svelte.ts';
import UploadSummary from './UploadSummary.svelte';
import { elapse, elapseUntil, fakeTime } from '#lib/testing/time.ts';

const pdf = (name: string) => ({
	file: new File(['%PDF-1.7'], name, { type: 'application/pdf' }),
	name
});

beforeEach(() => {
	signIn('user', { id: 'user-1' });
});

afterEach(() => {
	uploads.reset();
	session.clear();
});

describe('UploadSummary', () => {
	it('sums up what came of the uploads and stays until dismissed', async () => {
		fakeTime(); // the summary stays however long: a minute passes at once
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents': inTurn(
					() => acceptedOf('doc-1'),
					() => acceptedOf('doc-2'),
					() => problem(409, { existing_document_id: 'doc-old' })
				)
			})
		);
		render(UploadSummary);
		uploads.add({
			files: [pdf('a.pdf'), pdf('b.pdf'), pdf('twin.pdf')],
			skipped: [
				{ name: 'notes.txt', reason: 'type' },
				{ name: 'Scans/.DS_Store', reason: 'hidden' }
			]
		});
		const summary = await elapseUntil(() =>
			screen.getByRole('region', { name: m.upload_summary_label() })
		);
		const line = [
			m.upload_summary_uploaded({ count: 2 }),
			m.upload_summary_duplicate(),
			m.upload_summary_skipped({ count: 2 })
		].join(', ');
		// Shown, and said once all files are through.
		await elapseUntil(() => expect(within(summary).getAllByText(line)).toHaveLength(2));
		expect(summary.querySelector('[aria-live="polite"]')?.textContent).toBe(line);
		const twin = within(summary).getByText('twin.pdf').closest('li')!;
		expect(within(twin).getByText(m.upload_duplicate())).toBeTruthy();
		expect(
			within(twin).getByRole('button', { name: m.beam_open_named({ title: 'twin.pdf' }) })
		).toBeTruthy();
		const hidden = within(summary).getByText('Scans/.DS_Store').closest('li')!;
		expect(within(hidden).getByText(m.upload_skipped_hidden())).toBeTruthy();
		expect(
			within(within(summary).getByText('notes.txt').closest('li')!).getByText(
				m.upload_skipped_type()
			)
		).toBeTruthy();
		// The uploaded ones stand in the inbox; the summary does not list them.
		expect(within(summary).queryByText('a.pdf')).toBeNull();

		// It stays (nothing takes it away by itself) until dismissed.
		await elapse(60_000);
		expect(screen.getByRole('region', { name: m.upload_summary_label() })).toBeTruthy();
		await user.click(within(summary).getByRole('button', { name: m.upload_dismiss() }));
		expect(screen.queryByRole('region', { name: m.upload_summary_label() })).toBeNull();
	});

	it('leads a failed shared file back to its share, to try again', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'POST /api/v1/documents': () => problem(500, { detail: 'later' }) })
		);
		render(UploadSummary);
		uploads.add({ files: [pdf('shared.pdf')], skipped: [] }, { again: '/ui/share?id=12345' });
		uploads.add({ files: [pdf('dropped.pdf')], skipped: [] });
		const summary = await screen.findByRole('region', { name: m.upload_summary_label() });
		await waitFor(() => expect(uploads.active).toBe(false));
		const shared = within(summary).getByText('shared.pdf').closest('li')!;
		expect(within(shared).getByText('later')).toBeTruthy();
		expect(within(shared).getByRole('link', { name: m.retry() }).getAttribute('href')).toBe(
			'/ui/share?id=12345'
		);
		// A file dropped into the inbox is not kept anywhere: no way to send it again.
		const dropped = within(summary).getByText('dropped.pdf').closest('li')!;
		expect(within(dropped).queryByRole('link', { name: m.retry() })).toBeNull();
	});

	it('leads back to a share only once all of it is through: nothing is sent twice', async () => {
		const uploading = held();
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents': uploading.route }));
		render(UploadSummary);
		const files = [pdf('broken.pdf'), pdf('slow.pdf')];
		uploads.add({ files, skipped: [] }, { again: '/ui/share?id=12345' });
		await waitFor(() => expect(uploading.asked).toBe(2));
		uploading.answer(problem(500, { detail: 'later' }), 0);
		await screen.findByText('broken.pdf');
		expect(screen.queryByRole('link', { name: m.retry() })).toBeNull();
		uploading.answer(problem(500, { detail: 'later' }), 1);
		await waitFor(() => expect(screen.getAllByRole('link', { name: m.retry() })).toHaveLength(2));
	});

	it('shows the progress while files are on their way', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents': noAnswer }));
		render(UploadSummary);
		uploads.add({ files: [pdf('a.pdf'), pdf('b.pdf')], skipped: [] });
		const summary = await screen.findByRole('region', { name: m.upload_summary_label() });
		expect(within(summary).getByText(m.upload_running({ done: 0, total: 2 }))).toBeTruthy();
		expect(within(summary).getByRole('progressbar', { name: m.upload_title() })).toBeTruthy();
		// Nothing is said for each file on its way.
		expect(summary.querySelector('[aria-live="polite"]')?.textContent).toBe('');
		expect(
			(within(summary).getByRole('button', { name: m.upload_dismiss() }) as HTMLButtonElement)
				.disabled
		).toBe(true);
	});
});
