import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	fakeApi,
	noContent,
	notFound,
	problem,
	recording,
	type Sent,
	held
} from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { ruleOf } from '#lib/testing/rules.ts';
import { settled } from '#lib/testing/time.ts';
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
					'GET /api/v1/rules/old': () => ruleOf({ id: 'old', name: 'Alte Belege' }),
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

	it('stays hidden, with the reason, when showing it again fails', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'DELETE /api/v1/documents/doc-1/hidden': () =>
					problem(409, { detail: 'It is in the trash.' })
			})
		);
		const given = props({ by: 'erika' });
		render(HiddenBanner, given);
		const show = screen.getByRole('button', { name: m.document_unhide() });
		await userEvent.click(show);
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('It is in the trash.'));
		await waitFor(() => expect(isOff(show)).toBe(false));
		expect(given.onshown).not.toHaveBeenCalled();
	});

	it('names the rule that hid it, or a rule the caller may not read', async () => {
		render(HiddenBanner, props({ rule_id: 'old', rule_version: 2 }));
		expect(
			await screen.findByText(m.hidden_by_rule({ rule: quoted('Alte Belege') }), { exact: false })
		).toBeTruthy();
		render(HiddenBanner, props({ rule_id: 'other', rule_version: 1 }));
		await vi.waitFor(() => expect(sent.at(-1)?.path).toBe('/api/v1/rules/other'));
		await settled();
		expect(screen.getByText(m.hidden_by_some_rule(), { exact: false })).toBeTruthy();
	});

	it('keeps the rule by its name, asked once, while the view reads the document anew', async () => {
		const given = props({ rule_id: 'old', rule_version: 2 });
		const { rerender } = render(HiddenBanner, given);
		const named = m.hidden_by_rule({ rule: quoted('Alte Belege') });
		expect(await screen.findByText(named, { exact: false })).toBeTruthy();
		// The same state, a new object.
		await rerender({ ...given, hidden: { ...given.hidden } });
		expect(screen.getByText(named, { exact: false })).toBeTruthy();
		expect(screen.queryByText(m.hidden_by_some_rule(), { exact: false })).toBeNull();
		await settled();
		expect(sent.filter((call) => call.path === '/api/v1/rules/old')).toHaveLength(1);
	});

	it('drops the late answer for a rule replaced since', async () => {
		const late = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/rules/old': late.route,
				'GET /api/v1/rules/new': () => ruleOf({ id: 'new', name: 'Neue Belege' })
			})
		);
		const given = props({ rule_id: 'old', rule_version: 2 });
		const { rerender } = render(HiddenBanner, given);
		await rerender({ ...given, hidden: { ...given.hidden, rule_id: 'new', rule_version: 1 } });
		const named = m.hidden_by_rule({ rule: quoted('Neue Belege') });
		expect(await screen.findByText(named, { exact: false })).toBeTruthy();
		late.answer(ruleOf({ id: 'old', name: 'Alte Belege' }));
		await settled();
		expect(screen.getByText(named, { exact: false })).toBeTruthy();
	});

	it('does not name the rule it knew while it asks for the one that replaced it', async () => {
		const next = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/rules/old': () => ruleOf({ id: 'old', name: 'Alte Belege' }),
				'GET /api/v1/rules/new': next.route
			})
		);
		const given = props({ rule_id: 'old', rule_version: 2 });
		const { rerender } = render(HiddenBanner, given);
		expect(
			await screen.findByText(m.hidden_by_rule({ rule: quoted('Alte Belege') }), { exact: false })
		).toBeTruthy();
		await rerender({ ...given, hidden: { ...given.hidden, rule_id: 'new', rule_version: 1 } });
		await vi.waitFor(() => expect(next.asked).toBe(1));
		expect(screen.queryByText(quoted('Alte Belege'), { exact: false })).toBeNull();
		expect(screen.getByText(m.hidden_by_some_rule(), { exact: false })).toBeTruthy();
	});

	it('offers a reader nothing to do', () => {
		render(HiddenBanner, props({ by: 'erika' }, false));
		expect(screen.queryByRole('button')).toBeNull();
	});
});
