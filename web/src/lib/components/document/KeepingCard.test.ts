import { fireEvent, render, screen, within } from '@testing-library/svelte';
import type { ComponentProps } from 'svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';
import { weekdayDate } from '#lib/resubmission.ts';
import { fakeApi, holdReads, noContent, problem, recording, type Sent } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';
import KeepingCard from './KeepingCard.svelte';

type Document = components['schemas']['DocumentDetails'];

const document = { id: 'doc-1', title: 'Strom', space_id: 'home' } as Document;
const lookup = lookupOf({
	documentTypes: [{ id: 'invoice', name: 'Rechnung' }],
	tags: [{ id: 'tax', name: 'Steuer' }],
	users: [{ id: 'erika', display_name: 'Erika' }]
});

const resubmission = {
	resubmission: {
		day: '2026-01-15',
		note: 'Zahlung prüfen',
		set_at: '2026-01-08T09:00:00Z',
		set_by: 'erika',
		rule_id: null
	},
	rules: []
};

const retention = {
	retention: {
		until: '2036-12-31',
		kept_for_good: false,
		origin: 'document_type',
		source_id: 'invoice',
		set_by: null,
		set_at: null
	},
	done: true,
	sources: [
		{
			origin: 'document_type',
			source_id: 'invoice',
			period: { base: 'document_date', shift: { count: 10, unit: 'years' }, end_of: 'year' },
			until: '2036-12-31',
			kept_for_good: false
		},
		{
			origin: 'tag',
			source_id: 'tax',
			period: { base: 'document_date', shift: { count: 6, unit: 'years' }, end_of: 'year' },
			until: '2032-12-31',
			kept_for_good: false
		}
	]
};

let sent: Sent[] = [];

function serve(routes: Parameters<typeof fakeApi>[0] = {}) {
	sent = [];
	const api = fakeApi(
		recording(
			{
				'GET /api/v1/documents/doc-1/resubmission': () => resubmission,
				'GET /api/v1/documents/doc-1/retention': () => retention,
				'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }),
				'DELETE /api/v1/documents/doc-1/resubmission': () => noContent(),
				'PUT /api/v1/documents/doc-1/resubmission': async (request) => ({
					...resubmission,
					resubmission: { ...resubmission.resubmission, ...(await request.json()) }
				}),
				'PUT /api/v1/documents/doc-1/retention': () => retention,
				'DELETE /api/v1/documents/doc-1/retention': () => retention,
				...routes
			},
			sent
		)
	);
	vi.stubGlobal('fetch', api);
	return api;
}

beforeEach(() => void serve());

describe('KeepingCard', () => {
	it('shows its editors the resubmission, due, with its note, who set it, and that no rule reacts', async () => {
		const onchanged = vi.fn();
		render(KeepingCard, { document, lookup, editable: true, onchanged });
		expect(await screen.findByText(weekdayDate('2026-01-15'))).toBeTruthy();
		expect(screen.getByText(m.resubmission_due())).toBeTruthy();
		expect(screen.getByText('Zahlung prüfen')).toBeTruthy();
		expect(
			screen.getByText(
				m.resubmission_by({ name: 'Erika', date: formatDate('2026-01-08T09:00:00Z') })
			)
		).toBeTruthy();
		expect(screen.getByText(m.resubmission_no_rule_short(), { exact: false })).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.keeping_remove() }));
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(
			sent.some((call) => call.method === 'DELETE' && call.path.endsWith('/resubmission'))
		).toBe(true);
		// The button went with what it removed: the focus stands on the card.
		await vi.waitFor(() =>
			expect(globalThis.document.activeElement).toBe(
				screen.getByRole('region', { name: m.keeping_title() })
			)
		);
	});

	it('names each "Ändern" by what it changes', async () => {
		render(KeepingCard, { document, lookup, editable: true, onchanged: vi.fn() });
		const resubmission = await screen.findByRole('button', {
			name: m.keeping_change_resubmission()
		});
		const retention = screen.getByRole('button', { name: m.keeping_change_retention() });
		expect([resubmission.textContent?.trim(), retention.textContent?.trim()]).toEqual([
			m.keeping_change(),
			m.keeping_change()
		]);
	});

	it('says due and expired by the server’s day, not by the browser’s', async () => {
		// 11:00 UTC on 15 December: the 16th on Kiritimati, still the 15th on the server (Berlin).
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		vi.useFakeTimers({ now: new Date('2026-12-15T11:00:00Z'), toFake: ['Date'] });
		onTestFinished(() => {
			vi.useRealTimers();
		});
		serve({
			'GET /api/v1/documents/doc-1/resubmission': () => ({
				...resubmission,
				resubmission: { ...resubmission.resubmission, day: '2026-12-16' }
			}),
			'GET /api/v1/documents/doc-1/retention': () => ({
				...retention,
				retention: { ...retention.retention, until: '2026-12-16' }
			})
		});
		render(KeepingCard, { document, lookup, editable: true, onchanged: vi.fn() });
		expect(await screen.findByText(weekdayDate('2026-12-16'))).toBeTruthy();
		expect(screen.queryByText(m.resubmission_due())).toBeNull();
		expect(screen.getByText(formatDate('2026-12-16'))).toBeTruthy();
		expect(screen.queryByText(m.status_expired())).toBeNull();
	});

	it('shows the states it is given without asking the API', async () => {
		serve();
		render(KeepingCard, {
			document,
			lookup,
			editable: true,
			onchanged: vi.fn(),
			states: { resubmission, retention } as ComponentProps<typeof KeepingCard>['states']
		});
		expect(await screen.findByText(weekdayDate('2026-01-15'))).toBeTruthy();
		expect(screen.getAllByText(formatDate('2036-12-31'), { exact: false }).length).toBeGreaterThan(
			0
		);
		expect(sent).toEqual([]);
	});

	it('says nothing of a missing rule where one reacts to the resubmission', async () => {
		serve({
			'GET /api/v1/documents/doc-1/resubmission': () => ({
				...resubmission,
				rules: [{ id: 'resubmit', name: 'Wiedervorlage' }]
			})
		});
		render(KeepingCard, { document, lookup, editable: true, onchanged: vi.fn() });
		expect(await screen.findByText(weekdayDate('2026-01-15'))).toBeTruthy();
		expect(screen.queryByText(m.resubmission_no_rule_short(), { exact: false })).toBeNull();
	});

	it('marks a retention date of today or before as expired', async () => {
		serve({
			'GET /api/v1/documents/doc-1/retention': () => ({
				...retention,
				retention: { ...retention.retention, until: '2020-12-31' }
			})
		});
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		expect(await screen.findByText(formatDate('2020-12-31'))).toBeTruthy();
		expect(screen.getByText(m.status_expired())).toBeTruthy();
	});

	it('shows a reader no resubmission and offers nothing to change', async () => {
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		expect(await screen.findByText(m.retention_sources())).toBeTruthy();
		expect(screen.queryByText(m.rule_field_resubmission())).toBeNull();
		expect(screen.queryByRole('button')).toBeNull();
		expect(sent.some((call) => call.path.endsWith('/resubmission'))).toBe(false);
	});

	it('names where the retention date comes from and every period, the one that holds marked', async () => {
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		const sources = await screen.findByText(m.retention_sources());
		const list = within(sources.parentElement as HTMLElement);
		expect(
			screen.getByText(m.retention_from({ source: m.retention_source_type({ name: 'Rechnung' }) }))
		).toBeTruthy();
		expect(list.getByText(m.retention_source_tag({ name: 'Steuer' }))).toBeTruthy();
		expect(list.getAllByText(m.retention_holds())).toHaveLength(1);
		expect(list.getByText(formatDate('2032-12-31'))).toBeTruthy();
	});

	it('says of a period that keeps for good that it does, not that a date is missing', async () => {
		serve({
			'GET /api/v1/documents/doc-1/retention': () => ({
				...retention,
				sources: [
					...retention.sources,
					{
						origin: 'tag',
						source_id: 'keep',
						period: { never: true },
						until: null,
						kept_for_good: true
					}
				]
			})
		});
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		const sources = await screen.findByText(m.retention_sources());
		const list = within(sources.parentElement as HTMLElement);
		expect(list.getByText(m.retention_for_good())).toBeTruthy();
		expect(list.queryByText(m.retention_no_base())).toBeNull();
	});

	it('holds "Übernehmen" while no date is given', async () => {
		render(KeepingCard, { document, lookup, editable: true, onchanged: vi.fn() });
		await userEvent.click(
			await screen.findByRole('button', { name: m.keeping_change_retention() })
		);
		const apply = await screen.findByRole('button', { name: m.keeping_apply() });
		expect(apply).toHaveProperty('disabled', false);
		await fireEvent.input(screen.getByLabelText(m.rule_field_retention(), { selector: 'input' }), {
			target: { value: '' }
		});
		expect(apply).toHaveProperty('disabled', true);
		expect(sent.some((call) => call.method === 'PUT')).toBe(false);
	});

	it('keeps a document for good by hand', async () => {
		const onchanged = vi.fn();
		render(KeepingCard, { document, lookup, editable: true, onchanged });
		await screen.findByText(m.retention_sources());
		await userEvent.click(screen.getByRole('button', { name: m.keeping_change_retention() }));
		await userEvent.click(screen.getByRole('button', { name: m.retention_for_good_label() }));
		await userEvent.click(screen.getByRole('button', { name: m.keeping_apply() }));
		await vi.waitFor(() =>
			expect(sent.find((call) => call.method === 'PUT')?.body).toEqual({ never: true })
		);
		await vi.waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(screen.queryByRole('button', { name: m.retention_reset() })).toBeNull();
	});

	it('closes its dialogs and shows what they set at once, before it is read anew', async () => {
		const api = serve({
			'PUT /api/v1/documents/doc-1/retention': () => ({
				...retention,
				retention: { ...retention.retention, until: null, kept_for_good: true, origin: 'manual' }
			})
		});
		render(KeepingCard, { document, lookup, editable: true, onchanged: vi.fn() });
		await userEvent.click(
			await screen.findByRole('button', { name: m.keeping_change_resubmission() })
		);
		const later = await screen.findByRole('dialog');
		const note = within(later).getByLabelText(m.resubmit_note());
		holdReads(api);
		await userEvent.clear(note);
		await userEvent.type(note, 'Mahnung prüfen');
		await userEvent.click(within(later).getByRole('button', { name: m.document_resubmit() }));
		await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(screen.getByText('Mahnung prüfen')).toBeTruthy();

		expect(screen.queryByRole('button', { name: m.retention_reset() })).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.keeping_change_retention() }));
		await userEvent.click(screen.getByRole('button', { name: m.retention_for_good_label() }));
		await userEvent.click(screen.getByRole('button', { name: m.keeping_apply() }));
		await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		// Set by hand now.
		expect(screen.getByRole('button', { name: m.retention_reset() })).toBeTruthy();
	});

	it('resets a date set by hand', async () => {
		const onchanged = vi.fn();
		serve({
			'GET /api/v1/documents/doc-1/retention': () => ({
				...retention,
				retention: {
					...retention.retention,
					origin: 'manual',
					source_id: null,
					set_by: 'erika',
					set_at: '2026-01-08T09:00:00Z'
				}
			})
		});
		render(KeepingCard, { document, lookup, editable: true, onchanged });
		await userEvent.click(await screen.findByRole('button', { name: m.retention_reset() }));
		await vi.waitFor(() =>
			expect(
				sent.some((call) => call.method === 'DELETE' && call.path.endsWith('/retention'))
			).toBe(true)
		);
		await vi.waitFor(() =>
			expect(globalThis.document.activeElement).toBe(
				screen.getByRole('region', { name: m.keeping_title() })
			)
		);
	});

	it('keeps what it shows while the view reads the document anew', async () => {
		const given = { document, lookup, editable: true, onchanged: vi.fn() };
		const { rerender } = render(KeepingCard, given);
		expect(await screen.findByText(weekdayDate('2026-01-15'))).toBeTruthy();
		// The same state, a new object.
		await rerender({ ...given, document: { ...document } });
		expect(screen.getByText(weekdayDate('2026-01-15'))).toBeTruthy();
		expect(screen.getByText(formatDate('2036-12-31'), { selector: '.font-medium' })).toBeTruthy();
		await settled();
		expect(screen.getByText(weekdayDate('2026-01-15'))).toBeTruthy();
	});

	it('drops the late answer of an earlier read', async () => {
		let release = () => {};
		let asked = 0;
		serve({
			'GET /api/v1/documents/doc-1/retention': () => {
				asked += 1;
				if (asked > 1) return retention;
				return new Promise((resolve) => {
					release = () =>
						resolve({ ...retention, retention: { ...retention.retention, until: '2030-12-31' } });
				});
			}
		});
		const given = { document, lookup, editable: false, onchanged: vi.fn() };
		const { rerender } = render(KeepingCard, given);
		await vi.waitFor(() => expect(asked).toBe(1));
		await rerender({ ...given, document: { ...document } });
		expect(await screen.findByText(m.retention_sources())).toBeTruthy();
		release();
		await settled();
		expect(screen.queryByText(formatDate('2030-12-31'))).toBeNull();
	});

	it('drops the late failure of an earlier read', async () => {
		let fail = () => {};
		let asked = 0;
		serve({
			'GET /api/v1/documents/doc-1/retention': () => {
				asked += 1;
				if (asked > 1) return retention;
				return new Promise((resolve) => {
					fail = () => resolve(problem(500));
				});
			}
		});
		const given = { document, lookup, editable: false, onchanged: vi.fn() };
		const { rerender } = render(KeepingCard, given);
		await vi.waitFor(() => expect(asked).toBe(1));
		await rerender({ ...given, document: { ...document } });
		expect(await screen.findByText(m.retention_sources())).toBeTruthy();
		fail();
		await settled();
		expect(screen.queryByRole('alert')).toBeNull();
		expect(screen.getByText(m.retention_sources())).toBeTruthy();
	});

	it('says that the date waits until the document is done', async () => {
		serve({
			'GET /api/v1/documents/doc-1/retention': () => ({ retention: null, done: false, sources: [] })
		});
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		expect(await screen.findByText(m.retention_pending())).toBeTruthy();
		expect(screen.getByText(m.retention_pending_hint())).toBeTruthy();
	});

	it('says that the type a waiting date comes from is deleted', async () => {
		// The type it had then is deleted since; the date stays until the document is done.
		const kept = { ...retention.retention, source_id: 'deleted-type' };
		serve({
			'GET /api/v1/documents/doc-1/retention': () => ({ retention: kept, done: false, sources: [] })
		});
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		const name = m.retention_source_type({ name: m.retention_source_deleted() });
		expect(await screen.findByText(m.retention_from({ source: name }))).toBeTruthy();
		expect(screen.getByText(m.retention_pending_hint())).toBeTruthy();
	});
});
