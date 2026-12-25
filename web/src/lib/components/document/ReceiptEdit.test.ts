import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { changedOf, documentOf } from '#lib/testing/documents.ts';
import { left } from '#lib/testing/layers.ts';
import { fixedDate } from '#lib/testing/time.ts';
import ReceiptEdit from './ReceiptEdit.svelte';

describe('setting when a document came in', () => {
	it('takes day and time in the date field of the UI and saves them', async () => {
		let body: unknown = null;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'PATCH /api/v1/documents/doc-1': async (request) => {
					body = await request.json();
					return changedOf(documentOf({ id: 'doc-1' }));
				}
			})
		);
		const onchanged = vi.fn();
		render(ReceiptEdit, { documentId: 'doc-1', value: '2026-10-26T12:00:00Z', onchanged });
		await fireEvent.click(screen.getByRole('button', { name: m.files_received_edit() }));
		await screen.findByRole('dialog');
		const field = screen
			.getAllByLabelText(m.files_received_label())
			.find((element) => element.tagName === 'INPUT') as HTMLInputElement;
		expect(field.dataset.stand).toBe('DateInput');
		expect(field.type).toBe('datetime-local');
		await fireEvent.input(field, { target: { value: '2026-10-27T09:15' } });
		await fireEvent.click(screen.getByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(body).toEqual({ created_at: new Date('2026-10-27T09:15').toISOString() });
	});

	it('takes none ahead, says why one was refused, and opens again with the one that counts', async () => {
		fixedDate('2026-11-02T08:00:00Z');
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'PATCH /api/v1/documents/doc-1': () => problem(422, { detail: 'Not that day.' }) })
		);
		const onchanged = vi.fn();
		render(ReceiptEdit, { documentId: 'doc-1', value: '2026-10-26T12:00:00Z', onchanged });
		const open = screen.getByRole('button', { name: m.files_received_edit() });
		const field = () =>
			screen.getByLabelText<HTMLInputElement>(m.files_received_label(), { selector: 'input' });
		await fireEvent.click(open);
		const dialog = await screen.findByRole('dialog');
		expect(field().max).toBe('2026-11-02T09:00');
		await fireEvent.input(field(), { target: { value: '2026-10-27T09:15' } });
		await fireEvent.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(dialog.textContent).toContain('Not that day.'));
		expect(field().getAttribute('aria-invalid')).toBe('true');
		expect(onchanged).not.toHaveBeenCalled();
		await fireEvent.click(screen.getByRole('button', { name: m.cancel() }));
		await left('dialog');
		await fireEvent.click(open);
		await screen.findByRole('dialog');
		expect(field().value).toBe('2026-10-26T13:00');
		expect(field().getAttribute('aria-invalid')).toBeNull();
	});
});
