import { render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { NODE_LABELS } from '#lib/node-labels.ts';
import { m } from '#lib/paraglide/messages.js';
import { forgetPipeline } from '#lib/pipeline.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { operationOf } from '#lib/testing/documents.ts';
import { pipelineOf, graphOf } from '#lib/testing/pipeline.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { choose } from '#lib/testing/select.ts';
import { fakeApi, held, ruleDates } from '#lib/testing/api.ts';
import { BulkRun, type BulkAction } from '#lib/bulk.svelte.ts';
import { HOME, JOHN, householdOf } from '#lib/testing/master-data.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { MAX_CHOSEN, MODEL_CALLS, WARN_ABOVE } from '#lib/bulk.ts';
import { isOff } from '#lib/testing/greyed.ts';
import DocumentsBulkBar from './DocumentsBulkBar.svelte';
import { left, takeFromMenu, openMenu } from '#lib/testing/layers.ts';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';

const GRAPH = graphOf({
	receive: [],
	ocr: ['receive'],
	parse: ['ocr'],
	signal_llm: ['parse'],
	judge: ['signal_llm'],
	file: ['judge']
});

afterEach(() => {
	forgetPipeline();
});

function renderBar(
	count: number,
	merge: { blocked: string | null; start: () => void } | null = null,
	all = false,
	sums: string | null = null,
	props: { capped?: number; lookup?: Lookup } = {}
) {
	const onclear = vi.fn();
	const onend = vi.fn();
	const run = new BulkRun({
		onended: vi.fn(),
		onchanged: vi.fn(),
		names: () => ({ documents: [], lookup: null })
	});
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
		onclear,
		onend,
		...props
	});
	return { ...rendered, run, onclear, onend };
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
		const { run } = renderBar(0);
		onTestFinished(() => skippedDialog.close());
		expect(screen.queryByRole('button', { name: m.bulk_details() })).toBeNull();
		const last = operationOf({
			kind: 'confirm',
			status: 'done',
			total: 2,
			done: 2,
			changed: 1,
			skipped: [{ document_id: 'd2', reason: reasonOf('text', { text: 'in processing' }) }]
		});
		run.last = last;
		const details = await screen.findByRole('button', { name: m.bulk_details() });
		expect(screen.getByText(new RegExp(m.bulk_skipped({ count: '1' })))).toBeTruthy();
		await userEvent.click(details);
		expect(skippedDialog.shown?.skipped).toEqual(last.skipped);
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
				'GET /api/v1/pipeline': () => pipelineOf({ nodes: GRAPH }),
				'POST /api/v1/documents/bulk': async (request) => {
					sent.push(await request.json());
					return operationOf({ id: 'op', status: 'queued', total: 40 });
				}
			})
		);
		renderBar(40);
		const { dialog, step } = await reprocessDialog(40);
		const warning = m.bulk_reprocess_model({ calls: formatNumber(80) });
		// From the text recognition on, the model is asked too.
		await waitFor(() => expect(dialog.textContent).toContain(warning));
		await waitFor(() => expect(step.textContent).toContain(NODE_LABELS.ocr()));
		await choose(userEvent.setup(), step, 'judge');
		expect(dialog.textContent).not.toContain(warning);
		await userEvent.click(within(dialog).getByRole('button', { name: m.reprocess_title() }));
		await waitFor(() =>
			expect(sent).toEqual([
				{ document_ids: ['d1'], action: { kind: 'reprocess', from_node: 'judge' } }
			])
		);
	});

	it('says that the VLM reads as set, from the text recognition on', async () => {
		const vision = { model: 'vlm', endpoint: 'vlm.example:443', read: 'primary' as const };
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/pipeline': () => pipelineOf({ nodes: GRAPH, vision }) })
		);
		renderBar(3);
		const { dialog, step } = await reprocessDialog(3);
		const warning = m.reprocess_vision_primary({ endpoint: vision.endpoint, model: 'vlm' });
		await waitFor(() => expect(dialog.textContent).toContain(warning));
		expect(dialog.textContent).not.toContain(m.bulk_reprocess_vision());
		await choose(userEvent.setup(), step, 'judge');
		expect(dialog.textContent).not.toContain(warning);
	});

	it('says nothing of the model for a few documents', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/pipeline': () => pipelineOf({ nodes: GRAPH }) }));
		renderBar(3);
		const { dialog, step } = await reprocessDialog(3);
		await waitFor(() => expect(step.textContent).toContain(NODE_LABELS.ocr()));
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
	function serveBulk(count: number, all = false, lookup?: Lookup): unknown[] {
		const sent: unknown[] = [];
		const op = { id: 'op', total: count };
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...ruleDates(),
				'POST /api/v1/documents/bulk': async (request) => {
					sent.push(await request.json());
					return operationOf({ ...op, status: 'queued' });
				},
				'GET /api/v1/documents/bulk/op': () => operationOf({ ...op, status: 'done', done: count })
			})
		);
		renderBar(count, null, all, null, lookup ? { lookup } : {});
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
		await waitFor(() =>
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
		await waitFor(() => expect(sent).toEqual([{ document_ids: ['d1'], action: { kind: 'hide' } }]));
	});

	it('shows the chosen documents again', async () => {
		const sent = serveBulk(2);
		await takeFromMenu(more(), m.document_unhide());
		await waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d1'], action: { kind: 'unhide' } }])
		);
	});

	it.each([
		['hide', () => m.document_hide(), (documents: string) => m.bulk_hide_title({ documents })],
		[
			'unhide',
			() => m.document_unhide(),
			(documents: string) => m.bulk_unhide_title({ documents })
		],
		['delete', () => m.trash_move(), (documents: string) => m.bulk_trash_title({ documents })]
	])('asks, with the count, before it does %s to every hit', async (kind, label, title) => {
		const sent = serveBulk(5, true);
		await takeFromMenu(more(), label());
		const dialog = await screen.findByRole('alertdialog', { name: title(usageLabel(5)) });
		expect(sent).toEqual([]);
		await userEvent.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await left('alertdialog');
		expect(sent).toEqual([]);
		await takeFromMenu(more(), label());
		await userEvent.click(
			within(await screen.findByRole('alertdialog', { name: title(usageLabel(5)) })).getByRole(
				'button',
				{ name: label() }
			)
		);
		await waitFor(() => expect(sent).toEqual([{ document_ids: ['d1'], action: { kind } }]));
	});

	/** An action the API took, not begun yet. */
	const taken = operationOf({ id: 'op', kind: 'hide', status: 'queued', total: 2 });

	it('holds its actions from the click on, then shows how far the action has come', async () => {
		const started = held();
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/bulk': started.route }));
		renderBar(2);
		more().focus();
		await takeFromMenu(more(), m.document_hide());
		await waitFor(() => expect(started.asked).toBe(1));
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
		await waitFor(() => expect(started.asked).toBe(1));
		expect(within(dialog).getByRole('button', { name: m.bulk_set() })).toBeTruthy();
		started.answer(taken);
		await left(dialog);
	});

	const LOOKUP = householdOf({
		tags: [
			{ id: 'paid', name: 'Paid' },
			{ id: 'open', name: 'Open' },
			{ id: 'work', name: 'Work', scope: 'topic' },
			{ id: 'house', name: 'House', scope: 'topic' }
		],
		contacts: [
			{ id: 'c1', name: 'Muster Bank' },
			{ id: 'c2', name: 'Muster Energie' }
		],
		documentTypes: [
			{ id: 'invoice', name: 'Invoice' },
			{ id: 'letter', name: 'Letter' }
		]
	});

	// The popovers of the pickers count as hidden here.
	const hidden = { hidden: true };

	/** The popover of the tag picker in the group `label` of the dialog, opened. */
	async function picker(dialog: HTMLElement, label: string, add: string) {
		const group = within(dialog).getByRole('group', { name: label });
		await userEvent.click(within(group).getByRole('button', { name: add }));
		return waitFor(() => {
			const [popover] = screen
				.getAllByRole('dialog', hidden)
				.filter((each) => each !== dialog && each.isConnected);
			expect(popover).toBeTruthy();
			return popover;
		});
	}

	async function chooseIn(dialog: HTMLElement, label: string, wanted: string) {
		await choose(userEvent.setup(), within(dialog).getByLabelText(label), wanted);
	}

	type Kind = Exclude<
		BulkAction['kind'],
		// Each has a case of its own, here, with the page of the documents or on the trash page.
		| 'confirm'
		| 'delete'
		| 'hide'
		| 'unhide'
		| 'resubmit'
		| 'reprocess'
		| 'set_field'
		| 'restore'
		| 'purge'
	>;

	/** For each action with a dialog of one choice or more: how it is opened and filled, what
	 * sends it, and the action asked for. */
	const DIALOGS: Record<
		Kind,
		{
			open: () => Promise<unknown>;
			title: () => string;
			fill: (dialog: HTMLElement) => Promise<void>;
			submit: () => string;
			action: BulkAction;
		}
	> = {
		change_tags: {
			open: () => userEvent.click(screen.getByRole('button', { name: m.field_tags() })),
			title: () => m.bulk_tags_title(),
			fill: async (dialog) => {
				const adding = await picker(dialog, m.bulk_add(), m.field_tag_add());
				await userEvent.click(within(adding).getByLabelText('Paid'));
				await userEvent.click(within(adding).getByText(m.picker_done()));
				await left(adding);
				const removing = await picker(dialog, m.bulk_remove(), m.field_tag_add());
				// What is to be added is not offered to be taken away.
				expect(within(removing).queryByLabelText('Paid')).toBeNull();
				await userEvent.click(within(removing).getByLabelText('Open'));
				await userEvent.click(within(removing).getByText(m.picker_done()));
				await left(removing);
			},
			submit: () => m.bulk_change(),
			action: { kind: 'change_tags', add_tag_ids: ['paid'], remove_tag_ids: ['open'] }
		},
		set_contact: {
			open: () => userEvent.click(screen.getByRole('button', { name: m.field_contact() })),
			title: () => m.bulk_contact_title(),
			fill: (dialog) => chooseIn(dialog, m.field_contact(), 'c2'),
			submit: () => m.bulk_set(),
			action: { kind: 'set_contact', contact_id: 'c2' }
		},
		set_document_type: {
			open: () => userEvent.click(screen.getByRole('button', { name: m.bulk_type() })),
			title: () => m.bulk_type_title(),
			fill: (dialog) => chooseIn(dialog, m.field_document_type(), 'letter'),
			submit: () => m.bulk_set(),
			action: { kind: 'set_document_type', document_type_id: 'letter' }
		},
		set_topic: {
			open: () => takeFromMenu(more(), m.bulk_set_topic()),
			title: () => m.bulk_topic_title(),
			fill: async (dialog) => {
				const topics = await picker(dialog, m.field_topic(), m.picker_add_topic_label());
				await userEvent.click(within(topics).getByLabelText('House'));
				await left(topics);
			},
			submit: () => m.bulk_set(),
			action: { kind: 'set_topic', topic_id: 'house' }
		},
		move: {
			open: () => takeFromMenu(more(), m.bulk_move()),
			title: () => m.bulk_move_title(),
			fill: (dialog) => chooseIn(dialog, m.field_space(), HOME),
			submit: () => m.move_title(),
			action: { kind: 'move', space_id: HOME }
		}
	};

	it.each(Object.entries(DIALOGS))(
		'sends what was chosen for every chosen document: %s',
		async (_, { open, title, fill, submit, action }) => {
			signIn('user', { id: JOHN });
			const sent = serveBulk(2, false, LOOKUP);
			await open();
			const dialog = await screen.findByRole('dialog', { name: title() });
			await fill(dialog);
			await userEvent.click(within(dialog).getByRole('button', { name: submit() }));
			await waitFor(() => expect(sent).toEqual([{ document_ids: ['d1'], action }]));
		}
	);

	/** The dialog of an action on many, opened by `open`. */
	async function opened(open: () => Promise<unknown>, title: string) {
		await open();
		return screen.findByRole('dialog', { name: title });
	}
	const submitIn = (dialog: HTMLElement, name: string) =>
		within(dialog).getByRole('button', { name }) as HTMLButtonElement;

	it('changes no tags before one is chosen, and starts empty again after "Cancel"', async () => {
		serveBulk(2, false, LOOKUP);
		const tags = () => opened(DIALOGS.change_tags.open, m.bulk_tags_title());
		let dialog = await tags();
		expect(isOff(submitIn(dialog, m.bulk_change()))).toBe(true);
		const adding = await picker(dialog, m.bulk_add(), m.field_tag_add());
		await userEvent.click(within(adding).getByLabelText('Paid'));
		await userEvent.click(within(adding).getByText(m.picker_done()));
		await left(adding);
		expect(isOff(submitIn(dialog, m.bulk_change()))).toBe(false);
		await userEvent.click(submitIn(dialog, m.cancel()));
		await left(dialog);
		dialog = await tags();
		expect(within(dialog).queryByText('Paid')).toBeNull();
		expect(isOff(submitIn(dialog, m.bulk_change()))).toBe(true);
	});

	it('forgets the contact chosen before "Cancel"', async () => {
		const sent = serveBulk(2, false, LOOKUP);
		const contact = () => opened(DIALOGS.set_contact.open, m.bulk_contact_title());
		let dialog = await contact();
		await DIALOGS.set_contact.fill(dialog);
		await userEvent.click(submitIn(dialog, m.cancel()));
		await left(dialog);
		dialog = await contact();
		await userEvent.click(submitIn(dialog, m.bulk_set()));
		await waitFor(() =>
			expect(sent).toEqual([
				{ document_ids: ['d1'], action: { kind: 'set_contact', contact_id: null } }
			])
		);
	});

	it('moves nothing before a space is chosen', async () => {
		signIn('user', { id: JOHN });
		serveBulk(2, false, LOOKUP);
		const dialog = await opened(DIALOGS.move.open, m.bulk_move_title());
		expect(isOff(submitIn(dialog, m.move_title()))).toBe(true);
		await DIALOGS.move.fill(dialog);
		expect(isOff(submitIn(dialog, m.move_title()))).toBe(false);
	});

	it.each([
		[WARN_ABOVE, false],
		[WARN_ABOVE + 1, true]
	])('warns what the model costs above a number of documents: %i', async (count, warned) => {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/pipeline': () => pipelineOf({ nodes: GRAPH }) }));
		renderBar(count);
		const { dialog, step } = await reprocessDialog(count);
		await waitFor(() => expect(step.textContent).toContain(NODE_LABELS.ocr()));
		const warning = m.bulk_reprocess_model({ calls: formatNumber(count * MODEL_CALLS) });
		expect(dialog.textContent?.includes(warning)).toBe(warned);
	});

	it('takes the contact away where none is chosen', async () => {
		const sent = serveBulk(2, false, LOOKUP);
		await userEvent.click(screen.getByRole('button', { name: m.field_contact() }));
		const dialog = await screen.findByRole('dialog', { name: m.bulk_contact_title() });
		await userEvent.click(within(dialog).getByRole('button', { name: m.bulk_set() }));
		await waitFor(() =>
			expect(sent).toEqual([
				{ document_ids: ['d1'], action: { kind: 'set_contact', contact_id: null } }
			])
		);
	});

	it('chooses none and stays in the selection mode, which has its own way out', async () => {
		vi.stubGlobal('fetch', fakeApi());
		const { onclear, onend } = renderBar(2);
		const mode = () => screen.getByRole('button', { name: m.bulk_mode() });
		await takeFromMenu(mode(), m.bulk_select_none());
		expect(onclear).toHaveBeenCalledOnce();
		expect(onend).not.toHaveBeenCalled();
		await takeFromMenu(mode(), m.bulk_mode_end());
		expect(onend).toHaveBeenCalledOnce();
		expect(onclear).toHaveBeenCalledOnce();
	});

	it('says how many hits the search reaches where "all hits" are more', () => {
		renderBar(1000, null, true, null, { capped: 1000 });
		expect(screen.getByText(m.bulk_all_hits_capped({ count: formatNumber(1000) }))).toBeTruthy();
		expect(screen.queryByText(m.bulk_all_hits())).toBeNull();
	});

	it('says what the chosen documents of a lens add up to', () => {
		renderBar(3, null, false, 'Brutto 12.750,00 €');
		expect(screen.getByText('Brutto 12.750,00 €')).toBeTruthy();
	});
});
