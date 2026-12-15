import { fireEvent, render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, noContent, recording, type Sent } from '#lib/testing/api.ts';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import DocumentRowMenu from './DocumentRowMenu.svelte';

let sent: Sent[] = [];

beforeEach(() => {
	sent = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/documents/doc-1/resubmission': () => ({ resubmission: null, rules: [] }),
					'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }),
					'PUT /api/v1/documents/doc-1/resubmission': () => ({}),
					'PUT /api/v1/documents/doc-1/hidden': () => ({}),
					'DELETE /api/v1/documents/doc-1/hidden': () => noContent()
				},
				sent
			)
		)
	);
});

const document = (hidden: boolean) => ({
	id: 'doc-1',
	title: 'Strom',
	space_id: 'home',
	resubmission: null,
	hidden: hidden
		? { since: '2026-01-08T09:00:00Z', by: null, rule_id: null, rule_version: null }
		: null
});

async function openMenu() {
	await fireEvent.pointerDown(
		screen.getByRole('button', { name: m.document_row_menu({ title: 'Strom' }) }),
		{
			button: 0,
			pointerType: 'mouse'
		}
	);
}

describe('DocumentRowMenu', () => {
	it('hides a document and reads the list anew', async () => {
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(false), href: '/ui/documents/doc-1', onchanged });
		await openMenu();
		expect(await screen.findByRole('menuitem', { name: m.document_open() })).toBeTruthy();
		await userEvent.click(screen.getByRole('menuitem', { name: m.document_hide() }));
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			'PUT /api/v1/documents/doc-1/hidden'
		);
	});

	it('shows a hidden document again', async () => {
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(true), href: '/ui/documents/doc-1', onchanged });
		await openMenu();
		await userEvent.click(await screen.findByRole('menuitem', { name: m.document_unhide() }));
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			'DELETE /api/v1/documents/doc-1/hidden'
		);
	});

	it('resubmits it, saying that no rule reacts', async () => {
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(false), href: '/ui/documents/doc-1', onchanged });
		await openMenu();
		await userEvent.click(
			await screen.findByRole('menuitem', { name: m.document_resubmit_more() })
		);
		expect(await screen.findByText(m.resubmit_no_rule(), { exact: false })).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(sent.find((call) => call.method === 'PUT')?.body).toEqual({
			day: presetDay('week', serverDay.today()),
			note: ''
		});
	});

	it('resubmits it anew with the note it has', async () => {
		const resubmitted = {
			...document(false),
			resubmission: {
				day: '2026-01-15',
				note: 'Zahlung prüfen',
				set_at: '2026-01-08T09:00:00Z',
				set_by: null,
				rule_id: null
			}
		};
		render(DocumentRowMenu, {
			document: resubmitted,
			href: '/ui/documents/doc-1',
			onchanged: vi.fn()
		});
		await openMenu();
		await userEvent.click(
			await screen.findByRole('menuitem', { name: m.document_resubmit_more() })
		);
		expect(await screen.findByRole('textbox', { name: m.resubmit_note() })).toHaveProperty(
			'value',
			'Zahlung prüfen'
		);
	});
});
