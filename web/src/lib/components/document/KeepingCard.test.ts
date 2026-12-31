import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import type { ComponentProps } from 'svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { documentOf, keptFor, resubmissionOf, retentionOf } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { weekdayDate } from '#lib/resubmission.ts';
import {
	fakeApi,
	holdReads,
	noContent,
	problem,
	recording,
	type Sent,
	ruleDates,
	held,
	inTurn
} from '#lib/testing/api.ts';
import { settled, fixedDate, FAR_EAST } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';
import KeepingCard from './KeepingCard.svelte';

const document = documentOf({ title: 'Strom', space_id: 'home' });
const lookup = lookupOf({
	documentTypes: [{ id: 'invoice', name: 'Rechnung' }],
	tags: [{ id: 'tax', name: 'Steuer' }],
	users: [{ id: 'erika', display_name: 'Erika' }]
});

const resubmission = {
	resubmission: resubmissionOf({ set_by: 'erika' }),
	rules: []
};

const retention = {
	retention: retentionOf(),
	done: true,
	sources: [
		{
			origin: 'document_type',
			source_id: 'invoice',
			period: keptFor(10),
			until: '2036-12-31',
			kept_for_good: false
		},
		{
			origin: 'tag',
			source_id: 'tax',
			period: keptFor(6),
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
				...ruleDates(),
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
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(
			sent.some((call) => call.method === 'DELETE' && call.path.endsWith('/resubmission'))
		).toBe(true);
		// The button went with what it removed: the focus stands on the card.
		await waitFor(() =>
			expect(globalThis.document.activeElement).toBe(
				screen.getByRole('region', { name: m.keeping_title() })
			)
		);
		// The view reads the document anew once.
		expect(onchanged).toHaveBeenCalledOnce();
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
		fixedDate('2026-12-15T11:00:00Z', FAR_EAST);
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

	it('says nothing of a missing rule where no resubmission is set', async () => {
		serve({
			'GET /api/v1/documents/doc-1/resubmission': () => ({ resubmission: null, rules: [] })
		});
		render(KeepingCard, { document, lookup, editable: true, onchanged: vi.fn() });
		expect(await screen.findByRole('button', { name: m.document_resubmit() })).toBeTruthy();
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

	it('marks of two tags the one whose period holds', async () => {
		const tag = (source_id: string, years: number) => ({
			origin: 'tag',
			source_id,
			period: keptFor(years),
			until: `${2026 + years}-12-31`,
			kept_for_good: false
		});
		serve({
			'GET /api/v1/documents/doc-1/retention': () => ({
				...retention,
				retention: { ...retention.retention, origin: 'tag', source_id: 'tax' },
				sources: [tag('car', 6), tag('tax', 10)]
			})
		});
		render(KeepingCard, { document, lookup, editable: false, onchanged: vi.fn() });
		const row = (await screen.findByText(m.retention_holds())).closest('li')!;
		expect(row.textContent).toContain(m.retention_source_tag({ name: 'Steuer' }));
	});

	it('keeps the resubmission, with the reason, when removing it fails', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		serve({
			'DELETE /api/v1/documents/doc-1/resubmission': () => problem(409, { detail: 'In the trash.' })
		});
		const onchanged = vi.fn();
		render(KeepingCard, { document, lookup, editable: true, onchanged });
		const remove = await screen.findByRole('button', { name: m.keeping_remove() });
		await userEvent.click(remove);
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('In the trash.'));
		await waitFor(() => expect(isOff(remove)).toBe(false));
		expect(screen.getByText(weekdayDate('2026-01-15'))).toBeTruthy();
		expect(onchanged).not.toHaveBeenCalled();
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
		// Once: its period says the same as its day.
		const row = list.getByText(m.retention_for_good()).closest('li');
		expect(row?.querySelectorAll('span')).toHaveLength(2);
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
		// As the API answers from then on.
		const byHand = {
			...retention,
			retention: { ...retention.retention, until: null, kept_for_good: true, origin: 'manual' }
		};
		let kept = false;
		const now = () => (kept ? byHand : retention);
		serve({
			'GET /api/v1/documents/doc-1/retention': now,
			'PUT /api/v1/documents/doc-1/retention': () => {
				kept = true;
				return now();
			}
		});
		const onchanged = vi.fn();
		render(KeepingCard, { document, lookup, editable: true, onchanged });
		await screen.findByText(m.retention_sources());
		expect(screen.queryByRole('button', { name: m.retention_reset() })).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.keeping_change_retention() }));
		await userEvent.click(screen.getByRole('button', { name: m.retention_for_good_label() }));
		await userEvent.click(screen.getByRole('button', { name: m.keeping_apply() }));
		await waitFor(() =>
			expect(sent.find((call) => call.method === 'PUT')?.body).toEqual({ never: true })
		);
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		// Set by hand now.
		expect(await screen.findByRole('button', { name: m.retention_reset() })).toBeTruthy();
	});

	it('closes its dialogs and shows what they set at once, before it is read anew', async () => {
		const api = serve({
			'PUT /api/v1/documents/doc-1/retention': () => ({
				...retention,
				retention: { ...retention.retention, until: null, kept_for_good: true, origin: 'manual' }
			})
		});
		const resubmitted = { ...document, resubmission: resubmission.resubmission };
		render(KeepingCard, { document: resubmitted, lookup, editable: true, onchanged: vi.fn() });
		await userEvent.click(
			await screen.findByRole('button', { name: m.keeping_change_resubmission() })
		);
		const later = await screen.findByRole('dialog');
		const note = within(later).getByLabelText<HTMLInputElement>(m.resubmit_note());
		expect(note.value).toBe('Zahlung prüfen');
		holdReads(api);
		await userEvent.clear(note);
		await userEvent.type(note, 'Mahnung prüfen');
		await userEvent.click(within(later).getByRole('button', { name: m.document_resubmit() }));
		await left('dialog');
		expect(screen.getByText('Mahnung prüfen')).toBeTruthy();

		expect(screen.queryByRole('button', { name: m.retention_reset() })).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.keeping_change_retention() }));
		await userEvent.click(screen.getByRole('button', { name: m.retention_for_good_label() }));
		await userEvent.click(screen.getByRole('button', { name: m.keeping_apply() }));
		await left('dialog');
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
		await waitFor(() =>
			expect(
				sent.some((call) => call.method === 'DELETE' && call.path.endsWith('/retention'))
			).toBe(true)
		);
		await waitFor(() =>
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
		const kept = screen.getByText(m.rule_field_retention()).nextElementSibling;
		expect(kept?.textContent?.trim().startsWith(formatDate('2036-12-31'))).toBe(true);
		await settled();
		expect(screen.getByText(weekdayDate('2026-01-15'))).toBeTruthy();
	});

	it('keeps what it shows, the problem above, when it cannot be read anew', async () => {
		serve({
			'GET /api/v1/documents/doc-1/retention': inTurn(
				() => retention,
				() => problem(500)
			)
		});
		const given = { document, lookup, editable: true, onchanged: vi.fn() };
		const { rerender } = render(KeepingCard, given);
		await screen.findByText(weekdayDate('2026-01-15'));
		await rerender({ ...given, document: { ...document } });
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.getByText(weekdayDate('2026-01-15'))).toBeTruthy();
	});

	it('drops the late answer of an earlier read', async () => {
		const late = held();
		serve({
			'GET /api/v1/documents/doc-1/retention': inTurn(late.route, () => retention)
		});
		const given = { document, lookup, editable: false, onchanged: vi.fn() };
		const { rerender } = render(KeepingCard, given);
		await waitFor(() => expect(late.asked).toBe(1));
		await rerender({ ...given, document: { ...document } });
		expect(await screen.findByText(m.retention_sources())).toBeTruthy();
		late.answer({ ...retention, retention: { ...retention.retention, until: '2030-12-31' } });
		await settled();
		expect(screen.queryByText(formatDate('2030-12-31'))).toBeNull();
	});

	it('drops the late failure of an earlier read', async () => {
		const late = held();
		serve({
			'GET /api/v1/documents/doc-1/retention': inTurn(late.route, () => retention)
		});
		const given = { document, lookup, editable: false, onchanged: vi.fn() };
		const { rerender } = render(KeepingCard, given);
		await waitFor(() => expect(late.asked).toBe(1));
		await rerender({ ...given, document: { ...document } });
		expect(await screen.findByText(m.retention_sources())).toBeTruthy();
		late.answer(problem(500));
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
