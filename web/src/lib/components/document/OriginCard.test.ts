import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import OriginCard from './OriginCard.svelte';

type Origin = components['schemas']['OriginOut'];

const attachment: Origin = {
	mail: {
		mailbox: 'Haushalt',
		rule: null,
		role: 'attachment',
		filename: 'Rechnung 4711.pdf',
		subject: 'Ihre Rechnung',
		sender: [{ name: 'Stadtwerke', address: 'rechnung@stadtwerke.example' }],
		to: [{ name: '', address: 'erika@example.test' }],
		cc: [{ name: '', address: 'carl@example.test' }],
		sent_at: '2026-11-04T09:00:00Z',
		arrived_at: '2026-11-04T09:01:00Z',
		forwarded_by: [{ name: 'Ben', address: 'john@example.test' }],
		message_id: 'r-4711@stadtwerke.example',
		importance: 'high',
		keywords: ['Lekto', '$label1'],
		flag: 'green'
	},
	folder: null
};

describe('OriginCard', () => {
	let answer: Origin = attachment;
	let api = fakeApi();

	beforeEach(() => {
		api = fakeApi(
			Object.fromEntries(
				['d1', 'd2', 'd3'].map((id) => [`GET /api/v1/documents/${id}/origin`, () => answer])
			)
		);
		vi.stubGlobal('fetch', api);
	});

	it('names the mail a document came with', async () => {
		answer = attachment;
		render(OriginCard, { props: { documentId: 'd1' } });
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		expect(screen.getByText(m.origin_title())).toBeTruthy();
		expect(screen.getByText(m.origin_fallback())).toBeTruthy();
		expect(screen.getByText('Stadtwerke <rechnung@stadtwerke.example>')).toBeTruthy();
		expect(screen.getByText('erika@example.test')).toBeTruthy();
		expect(screen.getByText('Ben <john@example.test>')).toBeTruthy();
		expect(screen.getByText('Rechnung 4711.pdf')).toBeTruthy();
		expect(screen.getByText(m.origin_forwarded())).toBeTruthy();
		expect(screen.getByText('carl@example.test')).toBeTruthy();
		expect(screen.getByText(m.mail_importance_high())).toBeTruthy();
		expect(screen.getByText('Lekto, $label1')).toBeTruthy();
		expect(screen.getByText(m.mail_flag_green())).toBeTruthy();
		expect(calls(api)).toEqual(['GET /api/v1/documents/d1/origin']);
	});

	it('names the intake folder a document came from', async () => {
		answer = {
			mail: null,
			folder: {
				folder: 'Scanner',
				rule: 'Post',
				path: 'post/scan.pdf',
				subfolder: 'post',
				filename: 'scan.pdf',
				read_at: '2026-11-04T09:01:00Z'
			}
		};
		render(OriginCard, { props: { documentId: 'd2' } });
		expect(await screen.findByText('Scanner')).toBeTruthy();
		expect(screen.getByText(m.origin_channel_folder())).toBeTruthy();
		expect(screen.getByText('Post')).toBeTruthy();
		expect(screen.getByText('post/')).toBeTruthy();
		expect(screen.getByText('scan.pdf')).toBeTruthy();
		expect(screen.queryByText(m.origin_mailbox())).toBeNull();
	});

	it('leaves out what the mail had not or Lekto did not know', async () => {
		answer = {
			mail: {
				...attachment.mail!,
				role: 'cover',
				filename: 'Ihre Rechnung.eml',
				importance: 'normal',
				keywords: null,
				flag: null,
				cc: []
			},
			folder: null
		};
		render(OriginCard, { props: { documentId: 'd3' } });
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		for (const label of [
			m.origin_importance(),
			m.origin_keywords(),
			m.origin_flag(),
			m.origin_cc(),
			m.origin_file()
		]) {
			expect(screen.queryByText(label)).toBeNull();
		}
	});

	it('shows nothing for a document no channel brought', async () => {
		answer = { mail: null, folder: null };
		render(OriginCard, { props: { documentId: 'd2' } });
		await waitFor(() => expect(api).toHaveBeenCalled());
		await waitFor(() => expect(screen.queryByText(m.origin_title())).toBeNull());
	});

	it('keeps a load error on the card, with a way to try again', async () => {
		let down = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/d4/origin': () => (down ? problem(500) : attachment)
			})
		);
		render(OriginCard, { props: { documentId: 'd4' } });
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.getByText(m.origin_title())).toBeTruthy();
		down = false;
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('keeps nothing of the document before where the origin of the next cannot be read', async () => {
		answer = attachment;
		const { rerender } = render(OriginCard, { props: { documentId: 'd1' } });
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/d2/origin': () => problem(500) }));
		await rerender({ documentId: 'd2' });
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.queryByText('Haushalt')).toBeNull();
	});
});
