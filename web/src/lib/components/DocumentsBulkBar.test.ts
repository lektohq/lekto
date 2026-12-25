import { render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { NODE_LABELS } from '#lib/node-labels.ts';
import { m } from '#lib/paraglide/messages.js';
import { forgetPipeline } from '#lib/pipeline.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { choose } from '#lib/testing/select.ts';
import { fakeApi, held, ruleDates } from '#lib/testing/api.ts';
import { BulkRun } from '#lib/bulk.svelte.ts';
import { MAX_CHOSEN } from '#lib/bulk.ts';
import DocumentsBulkBar from './DocumentsBulkBar.svelte';
import { left, takeFromMenu, openMenu } from '#lib/testing/layers.ts';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';

const node = (name: string, requires: string[] = []) => ({ node: name, requires, waits_for: [] });
const GRAPH = [
	node('receive'),
	node('ocr', ['receive']),
	node('parse', ['ocr']),
	node('signal_llm', ['parse']),
	node('judge', ['signal_llm']),
	node('file', ['judge'])
];

afterEach(() => {
	forgetPipeline();
});

function renderBar(
	count: number,
	merge: { blocked: string | null; start: () => void } | null = null,
	all = false,
	sums: string | null = null
) {
	const ondetails = vi.fn();
	const run = new BulkRun({ onended: vi.fn(), onchanged: vi.fn(), ondetails });
	// The page stops its run when it is left; here the test ends it.
	onTestFinished(() => run.stop());
	const rendered = render(DocumentsBulkBar, {
		merge,
		count,
		all,
		sums,
		offerAll: null,
		limit: null,
		capped: null,
		selection: () => ({ ids: ['d1'], query: {} }),
		run,
		lookup: lookupOf(),
		onpage: vi.fn(),
		onall: vi.fn(),
		onclear: vi.fn(),
		onend: vi.fn()
	});
	return { ...rendered, run, ondetails };
}

/** What opens the menu of further actions. */
const more = () => screen.getByRole('button', { name: m.bulk_more() });

/** The dialog "Neu verarbeiten" of `count` documents, opened from the menu, and its choice of the
 * step to start from. */
async function reprocessDialog(count: number) {
	await takeFromMenu(more(), m.bulk_reprocess());
	const dialog = await screen.findByRole('dialog', {
		name: m.bulk_reprocess_title({ documents: usageLabel(count) })
	});
	const step = within(dialog).getByRole('combobox', { name: m.reprocess_from() });
	return { dialog, step };
}

describe('the selection bar of the documents', () => {
	it('keeps "Details" of what the last action skipped, until the next one', async () => {
		const { run, ondetails } = renderBar(0);
		expect(screen.queryByRole('button', { name: m.bulk_details() })).toBeNull();
		const last = {
			id: 'op-1',
			kind: 'confirm',
			status: 'done',
			total: 2,
			done: 2,
			changed: 1,
			unchanged: 0,
			skipped: [{ document_id: 'd2', reason: { code: 'text', params: { text: 'in processing' } } }],
			error: null,
			created_at: '2026-10-28T12:00:00Z',
			finished_at: '2026-10-28T12:00:05Z'
		} as NonNullable<typeof run.last>;
		run.last = last;
		const details = await screen.findByRole('button', { name: m.bulk_details() });
		expect(screen.getByText(new RegExp(m.bulk_skipped({ count: '1' })))).toBeTruthy();
		await userEvent.click(details);
		expect(ondetails).toHaveBeenCalledExactlyOnceWith(last);
		run.last = null;
		await waitFor(() =>
			expect(screen.queryByRole('button', { name: m.bulk_details() })).toBeNull()
		);
	});

	it('reprocesses from a chosen step, and says what the model costs for many', async () => {
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/pipeline': () => ({ nodes: GRAPH, vision: null }),
				'POST /api/v1/documents/bulk': async (request) => {
					sent.push(await request.json());
					return { id: 'op', status: 'queued', total: 40, done: 0, skipped: [] };
				}
			})
		);
		renderBar(40);
		const { dialog, step } = await reprocessDialog(40);
		const warning = m.bulk_reprocess_model({ calls: formatNumber(80) });
		// From the text recognition on, the model is asked too.
		await vi.waitFor(() => expect(dialog.textContent).toContain(warning));
		await vi.waitFor(() => expect(step.textContent).toContain(NODE_LABELS.ocr()));
		await choose(userEvent.setup(), step, 'judge');
		expect(dialog.textContent).not.toContain(warning);
		await userEvent.click(within(dialog).getByRole('button', { name: m.reprocess_title() }));
		await vi.waitFor(() =>
			expect(sent).toEqual([
				{ document_ids: ['d1'], action: { kind: 'reprocess', from_node: 'judge' } }
			])
		);
	});

	it('says that the VLM reads as set, from the text recognition on', async () => {
		const vision = { model: 'vlm', endpoint: 'vlm.example:443', read: 'primary' };
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/pipeline': () => ({ nodes: GRAPH, vision }) }));
		renderBar(3);
		const { dialog, step } = await reprocessDialog(3);
		const warning = m.reprocess_vision_primary({ endpoint: vision.endpoint, model: 'vlm' });
		await vi.waitFor(() => expect(dialog.textContent).toContain(warning));
		expect(dialog.textContent).not.toContain(m.bulk_reprocess_vision());
		await choose(userEvent.setup(), step, 'judge');
		expect(dialog.textContent).not.toContain(warning);
	});

	it('says nothing of the model for a few documents', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/pipeline': () => ({ nodes: GRAPH, vision: null }) })
		);
		renderBar(3);
		const { dialog, step } = await reprocessDialog(3);
		await vi.waitFor(() => expect(step.textContent).toContain(NODE_LABELS.ocr()));
		expect(dialog.textContent).not.toContain(m.bulk_reprocess_model({ calls: '6' }));
	});

	it('holds its actions above the ids one action takes, and says the way out', async () => {
		vi.stubGlobal('fetch', fakeApi());
		const actions = () =>
			[m.field_tags(), m.field_contact(), m.bulk_type(), m.bulk_more()].map(
				(name) => screen.getByRole('button', { name }) as HTMLButtonElement
			);
		const { unmount } = renderBar(MAX_CHOSEN);
		expect(actions().every((button) => !button.disabled)).toBe(true);
		expect(screen.queryByText(m.bulk_chosen_limit({ max: formatNumber(MAX_CHOSEN) }))).toBeNull();
		unmount();

		const one = renderBar(MAX_CHOSEN + 1);
		expect(actions().every((button) => button.disabled)).toBe(true);
		expect(screen.getByText(m.bulk_chosen_limit({ max: formatNumber(MAX_CHOSEN) }))).toBeTruthy();
		one.unmount();

		// Every hit goes without ids: no limit of ids holds it.
		renderBar(MAX_CHOSEN + 1, null, true);
		expect(actions().every((button) => !button.disabled)).toBe(true);
	});

	it('merges the chosen documents, or says why not', async () => {
		vi.stubGlobal('fetch', fakeApi({}));
		const start = vi.fn();
		const { rerender } = renderBar(2, { blocked: null, start });
		await takeFromMenu(more(), m.bulk_merge());
		expect(start).toHaveBeenCalled();
		await rerender({ merge: { blocked: m.bulk_merge_two(), start } });
		await openMenu(more());
		const item = await screen.findByRole('menuitem', { name: new RegExp(m.bulk_merge()) });
		expect(item.getAttribute('aria-disabled')).toBe('true');
		expect(item.textContent).toContain(m.bulk_merge_two());
	});

	/** The bar with `count` chosen documents, the actions it starts in `sent`. */
	function serveBulk(count: number, all = false): unknown[] {
		const sent: unknown[] = [];
		const op = { id: 'op', total: count, done: count, skipped: [] };
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...ruleDates(),
				'POST /api/v1/documents/bulk': async (request) => {
					sent.push(await request.json());
					return { ...op, status: 'queued', done: 0 };
				},
				'GET /api/v1/documents/bulk/op': () => ({ ...op, status: 'done' })
			})
		);
		renderBar(count, null, all);
		return sent;
	}

	it('resubmits the chosen documents', async () => {
		const sent = serveBulk(2);
		await takeFromMenu(more(), m.document_resubmit_more());
		const dialog = await screen.findByRole('dialog', {
			name: m.bulk_resubmit_title({ documents: usageLabel(2) })
		});
		expect(within(dialog).getByText(m.resubmit_many())).toBeTruthy();
		await userEvent.click(within(dialog).getByRole('button', { name: m.document_resubmit() }));
		await vi.waitFor(() =>
			expect(sent).toEqual([
				{
					document_ids: ['d1'],
					action: { kind: 'resubmit', day: presetDay('week', serverDay.today()), note: '' }
				}
			])
		);
	});

	it('hides the chosen documents', async () => {
		const sent = serveBulk(2);
		await takeFromMenu(more(), m.document_hide());
		await vi.waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d1'], action: { kind: 'hide' } }])
		);
	});

	it('shows the chosen documents again', async () => {
		const sent = serveBulk(2);
		await takeFromMenu(more(), m.document_unhide());
		await vi.waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d1'], action: { kind: 'unhide' } }])
		);
	});

	it.each([
		['hide', () => m.document_hide(), (documents: string) => m.bulk_hide_title({ documents })],
		['unhide', () => m.document_unhide(), (documents: string) => m.bulk_unhide_title({ documents })]
	])('asks, with the count, before it does %s to every hit', async (kind, label, title) => {
		const sent = serveBulk(5, true);
		await takeFromMenu(more(), label());
		const dialog = await screen.findByRole('alertdialog', { name: title(usageLabel(5)) });
		expect(sent).toEqual([]);
		await userEvent.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
		expect(sent).toEqual([]);
		await takeFromMenu(more(), label());
		await userEvent.click(
			within(await screen.findByRole('alertdialog', { name: title(usageLabel(5)) })).getByRole(
				'button',
				{ name: label() }
			)
		);
		await vi.waitFor(() => expect(sent).toEqual([{ document_ids: ['d1'], action: { kind } }]));
	});

	/** An action the API took, not begun yet. */
	const taken = { id: 'op', kind: 'hide', status: 'queued', total: 2, done: 0, skipped: [] };

	it('holds its actions from the click on, then shows how far the action has come', async () => {
		const started = held();
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/bulk': started.route }));
		renderBar(2);
		more().focus();
		await takeFromMenu(more(), m.document_hide());
		await vi.waitFor(() => expect(started.asked).toBe(1));
		// Held, not disabled: the focus comes back to the button of the menu.
		const names = [m.field_tags(), m.field_contact(), m.bulk_type(), m.bulk_more()];
		const actions = names.map((name) => screen.getByRole('button', { name }) as HTMLButtonElement);
		expect(actions.map((each) => each.getAttribute('aria-disabled'))).toEqual(
			names.map(() => 'true')
		);
		expect(actions.some((each) => each.disabled)).toBe(false);
		expect(document.activeElement).toBe(more());
		await userEvent.keyboard('{Enter}');
		for (const action of actions) await userEvent.click(action);
		expect(screen.queryByRole('menu')).toBeNull();
		expect(screen.queryByRole('dialog')).toBeNull();
		expect(
			(screen.getByRole('button', { name: m.bulk_mode() }) as HTMLButtonElement).disabled
		).toBe(true);
		started.answer(taken);
		await screen.findByText(m.bulk_running({ done: '0', total: '2' }));
		expect(started.asked).toBe(1);
		expect(screen.queryByRole('button', { name: m.bulk_more() })).toBeNull();
	});

	it('closes the dialog of an action once the API took it', async () => {
		const started = held();
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/bulk': started.route }));
		renderBar(2);
		await userEvent.click(screen.getByRole('button', { name: m.field_contact() }));
		const dialog = await screen.findByRole('dialog', { name: m.bulk_contact_title() });
		await userEvent.click(within(dialog).getByRole('button', { name: m.bulk_set() }));
		await vi.waitFor(() => expect(started.asked).toBe(1));
		expect(within(dialog).getByRole('button', { name: m.bulk_set() })).toBeTruthy();
		started.answer(taken);
		await left(dialog);
	});

	it('says what the chosen documents of a lens add up to', () => {
		renderBar(3, null, false, 'Brutto 12.750,00 €');
		expect(screen.getByText('Brutto 12.750,00 €')).toBeTruthy();
	});
});
