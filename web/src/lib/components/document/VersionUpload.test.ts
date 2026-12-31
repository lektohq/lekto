import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, problem, type Route } from '#lib/testing/api.ts';
import { documentOf } from '#lib/testing/documents.ts';
import { left } from '#lib/testing/layers.ts';
import VersionUpload from './VersionUpload.svelte';

const scan = new File(['%PDF'], 'scan.pdf', { type: 'application/pdf' });

/** Chooses the scan, and waits for the question. */
async function chooseScan() {
	await userEvent.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, scan);
	const title = m.version_replace_title({ title: 'Mietvertrag', file: 'scan.pdf' });
	expect(await screen.findByRole('alertdialog', { name: title })).toBeTruthy();
}

/** Chooses a file and agrees to put it in the place of the current version. */
async function replaceWith(answer: Route) {
	vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/doc-1/versions': answer }));
	const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
	const onchanged = vi.fn();
	render(VersionUpload, { documentId: 'doc-1', title: 'Mietvertrag', current: 2, onchanged });
	await chooseScan();
	expect(screen.getByText(m.version_replace_text({ number: '2' }))).toBeTruthy();
	await userEvent.click(screen.getByRole('button', { name: m.version_replace() }));
	return { success, onchanged };
}

describe('a new version of the file', () => {
	it('takes the place of the current one once agreed to', async () => {
		const { success, onchanged } = await replaceWith(() => documentOf());
		await left('alertdialog');
		expect(success).toHaveBeenCalledExactlyOnceWith(m.version_replaced_done());
		expect(onchanged).toHaveBeenCalledOnce();
	});

	it('asks about the same file again after one said no', async () => {
		render(VersionUpload, { documentId: 'doc-1', title: 'Mietvertrag' });
		await chooseScan();
		await userEvent.click(screen.getByRole('button', { name: m.cancel() }));
		await left('alertdialog');
		await chooseScan();
	});

	it('asks still when the file was refused, with the reason, and claims nothing', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const { success, onchanged } = await replaceWith(() => problem(415, { detail: 'No PDF.' }));
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('No PDF.'));
		expect(screen.getByRole('alertdialog')).toBeTruthy();
		expect(success).not.toHaveBeenCalled();
		expect(onchanged).not.toHaveBeenCalled();
	});
});
