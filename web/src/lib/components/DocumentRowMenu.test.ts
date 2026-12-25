import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'svelte-sonner';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, noContent, problem, recording, type Sent, ruleDates } from '#lib/testing/api.ts';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import DocumentRowMenu from './DocumentRowMenu.svelte';
import { documentOf, resubmissionOf } from '#lib/testing/documents.ts';
import { openMenu, takeFromMenu } from '#lib/testing/layers.ts';

let sent: Sent[] = [];

beforeEach(() => {
	sent = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/documents/doc-1/resubmission': () => ({ resubmission: null, rules: [] }),
					...ruleDates(),
					'PUT /api/v1/documents/doc-1/resubmission': () => ({
						resubmission: resubmissionOf(),
						rules: []
					}),
					'PUT /api/v1/documents/doc-1/hidden': () => noContent(),
					'DELETE /api/v1/documents/doc-1/hidden': () => noContent(),
					'DELETE /api/v1/documents/doc-1': () => noContent(),
					'POST /api/v1/documents/doc-1/restore': () => documentOf({ id: 'doc-1' })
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

const trigger = () => screen.getByRole('button', { name: m.document_row_menu({ title: 'Strom' }) });

describe('DocumentRowMenu', () => {
	it('hides a document and reads the list anew', async () => {
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(false), href: '/ui/documents/doc-1', onchanged });
		const menu = await openMenu(trigger());
		expect(within(menu).getByRole('menuitem', { name: m.document_open() })).toBeTruthy();
		await userEvent.click(within(menu).getByRole('menuitem', { name: m.document_hide() }));
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			'PUT /api/v1/documents/doc-1/hidden'
		);
	});

	it('shows a hidden document again', async () => {
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(true), href: '/ui/documents/doc-1', onchanged });
		await takeFromMenu(trigger(), m.document_unhide());
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			'DELETE /api/v1/documents/doc-1/hidden'
		);
	});

	it('says why it could not be hidden, and leaves the list as it is', async () => {
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'PUT /api/v1/documents/doc-1/hidden': () => problem(500, { detail: 'boom' })
			})
		);
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(false), href: '/ui/documents/doc-1', onchanged });
		await takeFromMenu(trigger(), m.document_hide());
		await vi.waitFor(() => expect(told).toHaveBeenCalled());
		expect(told.mock.calls[0]?.[0]).toContain('boom');
		expect(onchanged).not.toHaveBeenCalled();
	});

	it('takes it out of the trash again with "Undo" of the toast, and reads the list anew', async () => {
		const told = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(false), href: '/ui/documents/doc-1', onchanged });
		await takeFromMenu(trigger(), m.trash_move());
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
		const action = told.mock.calls[0]?.[1]?.action as { label: string; onClick: () => void };
		expect(action.label).toBe(m.trash_undo());
		action.onClick();
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalledTimes(2));
		expect(sent.map((call) => `${call.method} ${call.path}`)).toEqual([
			'DELETE /api/v1/documents/doc-1',
			'POST /api/v1/documents/doc-1/restore'
		]);
	});

	it('resubmits it, saying that no rule reacts', async () => {
		const onchanged = vi.fn();
		render(DocumentRowMenu, { document: document(false), href: '/ui/documents/doc-1', onchanged });
		await takeFromMenu(trigger(), m.document_resubmit_more());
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
			resubmission: resubmissionOf()
		};
		render(DocumentRowMenu, {
			document: resubmitted,
			href: '/ui/documents/doc-1',
			onchanged: vi.fn()
		});
		await takeFromMenu(trigger(), m.document_resubmit_more());
		expect(await screen.findByRole('textbox', { name: m.resubmit_note() })).toHaveProperty(
			'value',
			'Zahlung prüfen'
		);
	});
});
