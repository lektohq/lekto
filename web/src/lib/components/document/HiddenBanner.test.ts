import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, noContent, notFound, recording, type Sent } from '#lib/testing/api.ts';
import HiddenBanner from './HiddenBanner.svelte';

const users = [{ id: 'erika', username: 'erika', display_name: 'Erika' }] as never;
const since = '2026-01-08T09:00:00Z';
let sent: Sent[] = [];

beforeEach(() => {
	sent = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/rules/old': () => ({ id: 'old', name: 'Alte Belege' }),
					'GET /api/v1/rules/other': () => notFound('rule', 'other'),
					'DELETE /api/v1/documents/doc-1/hidden': () => noContent()
				},
				sent
			)
		)
	);
});

const props = (hidden: object, editable = true) => ({
	id: 'doc-1',
	title: 'Strom',
	hidden: { since, by: null, rule_id: null, rule_version: null, ...hidden },
	users,
	editable,
	onshown: vi.fn()
});

describe('HiddenBanner', () => {
	it('says since when and who hid it, and its editors show it again', async () => {
		const given = props({ by: 'erika' });
		render(HiddenBanner, given);
		expect(screen.getByText(m.hidden_banner_title({ date: formatDate(since) }))).toBeTruthy();
		expect(screen.getByText(m.hidden_by({ name: 'Erika' }), { exact: false })).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.document_unhide() }));
		await vi.waitFor(() => expect(given.onshown).toHaveBeenCalled());
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			'DELETE /api/v1/documents/doc-1/hidden'
		);
	});

	it('names the rule that hid it, or a rule the caller may not read', async () => {
		render(HiddenBanner, props({ rule_id: 'old', rule_version: 2 }));
		expect(
			await screen.findByText(m.hidden_by_rule({ rule: quoted('Alte Belege') }), { exact: false })
		).toBeTruthy();
		render(HiddenBanner, props({ rule_id: 'other', rule_version: 1 }));
		expect(await screen.findByText(m.hidden_by_some_rule(), { exact: false })).toBeTruthy();
	});

	it('offers a reader nothing to do', () => {
		render(HiddenBanner, props({ by: 'erika' }, false));
		expect(screen.queryByRole('button')).toBeNull();
	});
});
