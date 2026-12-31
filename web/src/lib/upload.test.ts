// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { intakeOf } from '#lib/intake.ts';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, problem, type Route, held, inTurn } from '#lib/testing/api.ts';
import { settled, turn } from '#lib/testing/time.ts';
import { acceptedOf } from '#lib/testing/documents.ts';
import { PARALLEL, Uploads } from './upload.svelte.ts';

const pdf = (name: string) => new File(['%PDF-1.7'], name, { type: 'application/pdf' });

/** The API, which answers the uploads with `route`. */
function serve(route: Route) {
	vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents': route }));
}

beforeEach(() => {
	signIn('user', { id: 'user-1' });
});

afterEach(() => {
	session.clear();
});

describe('uploads', () => {
	it('sends a few at a time', async () => {
		const uploading = held();
		serve(uploading.route);
		const uploads = new Uploads();
		uploads.add(intakeOf(['a', 'b', 'c', 'd', 'e'].map((name) => pdf(`${name}.pdf`))));
		await waitFor(() => expect(uploading.asked).toBe(PARALLEL));
		expect(PARALLEL).toBe(3);
		expect(uploads.items.map((item) => item.state)).toEqual([
			'uploading',
			'uploading',
			'uploading',
			'waiting',
			'waiting'
		]);
		uploading.answer(acceptedOf('doc-0'));
		// Done, it makes room for the next one; the fifth waits.
		await waitFor(() => expect(uploading.asked).toBe(PARALLEL + 1));
		expect(uploads.items.filter((item) => item.state === 'uploading')).toHaveLength(PARALLEL);
		for (let index = 1; index < 5; index++) {
			await waitFor(() => expect(uploading.asked).toBeGreaterThan(index));
			uploading.answer(acceptedOf(`doc-${index}`), index);
		}
		await waitFor(() => expect(uploads.active).toBe(false));
		expect(uploads.counts).toMatchObject({ uploaded: 5, done: 5, total: 5 });
	});

	it('tells duplicates with the document already there, too large and foreign files', async () => {
		serve(
			inTurn(
				() => acceptedOf('doc-new'),
				() => problem(409, { existing_document_id: 'doc-old' }),
				() => problem(409),
				() => problem(413),
				() => problem(415),
				() => problem(500, { detail: 'an unexpected error occurred' })
			)
		);
		const uploads = new Uploads();
		uploads.add({
			files: ['new', 'twin', 'unseen', 'huge', 'fake', 'broken'].map((name) => ({
				file: pdf(`${name}.pdf`),
				name: `${name}.pdf`
			})),
			skipped: [{ name: 'notes.txt', reason: 'type' }]
		});
		await waitFor(() => expect(uploads.active).toBe(false));
		const byName = Object.fromEntries(uploads.items.map((item) => [item.name, item]));
		expect(byName['notes.txt']).toMatchObject({ state: 'skipped', reason: 'type' });
		expect(byName['new.pdf']).toMatchObject({ state: 'uploaded', documentId: 'doc-new' });
		expect(byName['twin.pdf']).toMatchObject({ state: 'duplicate', documentId: 'doc-old' });
		// Every file exists once: one in a space the caller cannot see comes without an id.
		expect(byName['unseen.pdf']).toMatchObject({ state: 'duplicate', documentId: null });
		expect(byName['huge.pdf']).toMatchObject({ state: 'skipped', reason: 'too_large' });
		expect(byName['fake.pdf']).toMatchObject({ state: 'skipped', reason: 'type' });
		expect(byName['broken.pdf']).toMatchObject({
			state: 'failed',
			message: 'an unexpected error occurred'
		});
		expect(uploads.counts).toMatchObject({ uploaded: 1, duplicates: 2, skipped: 3, failed: 1 });
	});

	it('tells of every file sent what came of it, and where a failed one can be tried again', async () => {
		serve(
			inTurn(
				() => acceptedOf('doc-new'),
				() => problem(500),
				() => problem(409)
			)
		);
		const uploads = new Uploads();
		const files = ['new', 'broken', 'twin'].map((name) => pdf(`${name}.pdf`));
		const settled: [string, string][] = [];
		uploads.add(intakeOf(files), {
			settled: (file, state) => settled.push([file.name, state]),
			again: '/ui/share?id=12345'
		});
		await waitFor(() => expect(uploads.active).toBe(false));
		expect(settled.sort()).toEqual([
			['broken.pdf', 'failed'],
			['new.pdf', 'uploaded'],
			['twin.pdf', 'duplicate']
		]);
		const byName = Object.fromEntries(uploads.items.map((item) => [item.name, item]));
		expect(byName['broken.pdf'].again).toBe('/ui/share?id=12345');

		// Handed over again: what failed before is told anew, not twice.
		serve(() => acceptedOf('doc-late'));
		uploads.add(intakeOf([files[1]]), { again: '/ui/share?id=12345' });
		await waitFor(() => expect(uploads.active).toBe(false));
		expect(uploads.items.filter((item) => item.name === 'broken.pdf')).toHaveLength(1);
		expect(uploads.counts).toMatchObject({ uploaded: 2, duplicates: 1, failed: 0 });
	});

	it('sends what still waits once all sent before it failed', async () => {
		serve(() => problem(500));
		const uploads = new Uploads();
		uploads.add(intakeOf(Array.from({ length: PARALLEL + 1 }, (_, index) => pdf(`${index}.pdf`))));
		await waitFor(() => expect(uploads.active).toBe(false));
		expect(uploads.counts).toMatchObject({ failed: PARALLEL + 1 });
	});

	it('keeps what failed of one share while another is handed over again', async () => {
		serve(() => problem(500));
		const uploads = new Uploads();
		uploads.add(intakeOf([pdf('one.pdf')]), { again: '/ui/share?id=1' });
		uploads.add(intakeOf([pdf('two.pdf')]), { again: '/ui/share?id=2' });
		await waitFor(() => expect(uploads.active).toBe(false));
		serve(() => acceptedOf('doc-one'));
		uploads.add(intakeOf([pdf('one.pdf')]), { again: '/ui/share?id=1' });
		await waitFor(() => expect(uploads.active).toBe(false));
		expect(uploads.items.map((item) => [item.name, item.state])).toEqual([
			['two.pdf', 'failed'],
			['one.pdf', 'uploaded']
		]);
	});

	it('knows from its start to its result that a share is on its way', async () => {
		const uploading = held();
		serve(uploading.route);
		const uploads = new Uploads();
		uploads.add(intakeOf([pdf('a.pdf')]), { again: '/ui/share?id=1' });
		uploads.add(intakeOf([pdf('b.pdf')]));
		expect(uploads.busy('/ui/share?id=1')).toBe(true);
		expect(uploads.busy('/ui/share?id=2')).toBe(false);
		await waitFor(() => expect(uploading.asked).toBe(2));
		uploading.answer(acceptedOf('doc-a'), 0);
		await waitFor(() => expect(uploads.busy('/ui/share?id=1')).toBe(false));
		expect(uploads.active).toBe(true);
		uploading.answer(acceptedOf('doc-b'), 1);
		await waitFor(() => expect(uploads.active).toBe(false));
	});

	it('sends only the file, by its own name: the document lands in the personal space', async () => {
		const uploading = held();
		serve(uploading.route);
		// The forms as built.
		const append = vi.spyOn(FormData.prototype, 'append');
		try {
			const uploads = new Uploads();
			uploads.add(intakeOf([pdf('a.pdf')]));
			// From a dropped folder: its path is for the summary only.
			uploads.add({ files: [{ file: pdf('b.pdf'), name: 'Scans/b.pdf' }], skipped: [] });
			await waitFor(() => expect(uploading.asked).toBe(2));
			expect(
				append.mock.calls.map(([name, value, filename]) => [
					name,
					value instanceof File ? value.name : value,
					filename
				])
			).toEqual([
				['file', 'a.pdf', 'a.pdf'],
				['file', 'b.pdf', 'b.pdf']
			]);
		} finally {
			append.mockRestore();
		}
	});

	it('sends nothing of what still waits once everything is forgotten', async () => {
		const uploading = held();
		serve(uploading.route);
		const uploads = new Uploads();
		uploads.add(intakeOf(['a', 'b', 'c', 'd', 'e'].map((name) => pdf(`${name}.pdf`))));
		await waitFor(() => expect(uploading.asked).toBe(PARALLEL));
		uploads.reset();
		signIn('user', { id: 'user-2' });
		for (let index = 0; index < PARALLEL; index++) uploading.answer(acceptedOf('doc'), index);
		await settled();
		await turn();
		expect(uploading.asked).toBe(PARALLEL);
		expect(uploads.items).toEqual([]);
	});

	it('forgets what is finished when dismissed, not what is on its way', async () => {
		const uploading = held();
		serve(uploading.route);
		const uploads = new Uploads();
		uploads.add({
			files: [{ file: pdf('a.pdf'), name: 'a.pdf' }],
			skipped: [{ name: '.x', reason: 'hidden' }]
		});
		await waitFor(() => expect(uploading.asked).toBe(1));
		uploads.dismiss();
		expect(uploads.items.map((item) => item.name)).toEqual(['a.pdf']);
		uploading.answer(acceptedOf('doc-a'));
		await waitFor(() => expect(uploads.active).toBe(false));
		uploads.dismiss();
		expect(uploads.items).toEqual([]);
	});
});
