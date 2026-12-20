import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { NODE_LABELS } from '#lib/node-labels.ts';
import { m } from '#lib/paraglide/messages.js';
import { forgetPipeline } from '#lib/pipeline.ts';
import { choose } from '#lib/testing/select.ts';
import { fakeApi } from '#lib/testing/api.ts';
import { BulkRun } from '#lib/bulk.svelte.ts';
import { MAX_CHOSEN } from '#lib/bulk.ts';
import DocumentsBulkBar from './DocumentsBulkBar.svelte';
import { left } from '#lib/testing/layers.ts';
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
	const run = new BulkRun(vi.fn());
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
		lookup: { contacts: [], documentTypes: [], tags: [], fields: [], spaces: [], users: [] },
		onpage: vi.fn(),
		onall: vi.fn(),
		onclear: vi.fn(),
		onend: vi.fn()
	});
	return { ...rendered, run };
}

describe('the selection bar of the documents', () => {
	it('keeps "Details" of what the last action skipped, until the next one', async () => {
		const { run } = renderBar(0);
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
		expect(run.skipped).toStrictEqual(last);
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
		const more = screen.getByRole('button', { name: m.bulk_more() });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(await screen.findByRole('menuitem', { name: m.bulk_reprocess() }));
		const dialog = await screen.findByRole('dialog', {
			name: m.bulk_reprocess_title({ documents: usageLabel(40) })
		});
		const warning = m.bulk_reprocess_model({ calls: formatNumber(80) });
		// From the text recognition on, the model is asked too.
		await vi.waitFor(() => expect(dialog.textContent).toContain(warning));
		const step = within(dialog).getByRole('combobox', { name: m.reprocess_from() });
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
		await fireEvent.pointerDown(screen.getByRole('button', { name: m.bulk_more() }), {
			button: 0,
			pointerType: 'mouse'
		});
		await userEvent.click(await screen.findByRole('menuitem', { name: m.bulk_reprocess() }));
		const dialog = await screen.findByRole('dialog');
		const warning = m.reprocess_vision_primary({ endpoint: vision.endpoint, model: 'vlm' });
		await vi.waitFor(() => expect(dialog.textContent).toContain(warning));
		expect(dialog.textContent).not.toContain(m.bulk_reprocess_vision());
		const step = within(dialog).getByRole('combobox', { name: m.reprocess_from() });
		await choose(userEvent.setup(), step, 'judge');
		expect(dialog.textContent).not.toContain(warning);
	});

	it('says nothing of the model for a few documents', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/pipeline': () => ({ nodes: GRAPH, vision: null }) })
		);
		renderBar(3);
		await fireEvent.pointerDown(screen.getByRole('button', { name: m.bulk_more() }), {
			button: 0,
			pointerType: 'mouse'
		});
		await userEvent.click(await screen.findByRole('menuitem', { name: m.bulk_reprocess() }));
		const dialog = await screen.findByRole('dialog');
		const step = within(dialog).getByRole('combobox', { name: m.reprocess_from() });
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
		const more = screen.getByRole('button', { name: m.bulk_more() });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(await screen.findByRole('menuitem', { name: m.bulk_merge() }));
		expect(start).toHaveBeenCalled();
		await left('menu');
		await rerender({ merge: { blocked: m.bulk_merge_two(), start } });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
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
				'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }),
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
		const more = screen.getByRole('button', { name: m.bulk_more() });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(
			await screen.findByRole('menuitem', { name: m.document_resubmit_more() })
		);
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
		const more = screen.getByRole('button', { name: m.bulk_more() });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(await screen.findByRole('menuitem', { name: m.document_hide() }));
		await vi.waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d1'], action: { kind: 'hide' } }])
		);
	});

	it('shows the chosen documents again', async () => {
		const sent = serveBulk(2);
		const more = screen.getByRole('button', { name: m.bulk_more() });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(await screen.findByRole('menuitem', { name: m.document_unhide() }));
		await vi.waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d1'], action: { kind: 'unhide' } }])
		);
	});

	it.each([
		['hide', () => m.document_hide(), (documents: string) => m.bulk_hide_title({ documents })],
		['unhide', () => m.document_unhide(), (documents: string) => m.bulk_unhide_title({ documents })]
	])('asks, with the count, before it does %s to every hit', async (kind, label, title) => {
		const sent = serveBulk(5, true);
		const more = screen.getByRole('button', { name: m.bulk_more() });
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(await screen.findByRole('menuitem', { name: label() }));
		const dialog = await screen.findByRole('alertdialog', { name: title(usageLabel(5)) });
		expect(sent).toEqual([]);
		await userEvent.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
		expect(sent).toEqual([]);
		await fireEvent.pointerDown(more, { button: 0, pointerType: 'mouse' });
		await userEvent.click(await screen.findByRole('menuitem', { name: label() }));
		await userEvent.click(
			within(await screen.findByRole('alertdialog', { name: title(usageLabel(5)) })).getByRole(
				'button',
				{ name: label() }
			)
		);
		await vi.waitFor(() => expect(sent).toEqual([{ document_ids: ['d1'], action: { kind } }]));
	});

	it('says what the chosen documents of a lens add up to', () => {
		renderBar(3, null, false, 'Brutto 12.750,00 €');
		expect(screen.getByText('Brutto 12.750,00 €')).toBeTruthy();
	});
});
