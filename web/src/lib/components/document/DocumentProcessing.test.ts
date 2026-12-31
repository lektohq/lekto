import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { goto } from '$app/navigation';
import { NODE_LABELS } from '#lib/node-labels.ts';
import type { components } from '#lib/api/schema.ts';
import { desktop, wideDesktop } from '#lib/desktop.svelte.ts';
import { formatDuration } from '#lib/duration.ts';
import { m } from '#lib/paraglide/messages.js';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import DocumentProcessing from './DocumentProcessing.svelte';
import { events } from '#lib/events.svelte.ts';
import { calls, fakeApi, held, inTurn, noAnswer, problem, type Route } from '#lib/testing/api.ts';
import { documentOf, filesOf, processingOf, trashOf } from '#lib/testing/documents.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { graphOf, logEntry, confirmedEntry } from '#lib/testing/pipeline.ts';
import { elapse, fakeTime, settled } from '#lib/testing/time.ts';

type Document = components['schemas']['DocumentDetails'];

vi.mock('$app/navigation', () => ({
	beforeNavigate: vi.fn(),
	goto: vi.fn(async (href: string) =>
		(await import('#lib/testing/page-state.svelte.ts')).goTo(href, { id: 'doc-1' })
	)
}));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

const graph = graphOf({
	receive: [],
	ocr: ['receive'],
	pages: ['receive'],
	signal_llm: ['ocr'],
	signal_neighbours: ['ocr'],
	judge: ['signal_llm', 'signal_neighbours'],
	file: ['judge']
});

type NodeState = Document['processing']['nodes'][number];

function state(
	node: NodeState['node'],
	outcome: NodeState['outcome'],
	status: NodeState['status'] = 'done'
): NodeState {
	return {
		node,
		status,
		outcome,
		started_at: status === 'waiting' ? null : '2026-10-13T09:14:22Z',
		finished_at: status === 'done' ? '2026-10-13T09:14:28Z' : null,
		deadline: null
	};
}

function documentAt(
	run: number,
	status: Document['processing']['status'],
	nodes: Document['processing']['nodes']
): Document {
	return documentOf({ space_id: 's-mine', processing: processingOf({ status, run, nodes }) });
}

/** The details of the step open beside the cards, once they are there. */
function details(container: HTMLElement): Promise<HTMLElement> {
	return waitFor(() => {
		const panel = container.querySelector<HTMLElement>('#step-details');
		expect(panel).not.toBeNull();
		return panel!;
	});
}

/** Run 2 through to the filing, every step ok; `receiving` of the receiving step. */
function finishedRun(receiving: Partial<NodeState> = {}): Document {
	return documentAt(2, 'completed', [
		{ ...state('receive', 'ok'), ...receiving },
		...(['ocr', 'pages', 'signal_llm', 'signal_neighbours', 'judge', 'file'] as const).map((node) =>
			state(node, 'ok')
		)
	]);
}

const document = documentAt(1, 'review', [
	state('receive', 'ok'),
	state('ocr', 'ok'),
	state('pages', 'ok'),
	state('signal_llm', 'ok'),
	state('signal_neighbours', 'ok'),
	state('judge', 'uncertain'),
	state('file', null, 'waiting')
]);

const proposed = logEntry('signal_llm', 1, {
	model_version: 'qwen3:8b',
	output: {
		proposal: {
			sender: { value: 'Muster Bäckerei' },
			recipient: 'Jane Doe',
			document_type: 'Lohnabrechnung'
		},
		tokens: [
			{ prompt: 2318, completion: 184, usage: { prompt_tokens: 2318, completion_tokens: 184 } }
		]
	},
	started_at: '2026-10-13T09:14:22Z',
	duration_ms: 6300
});

const judged = {
	...proposed,
	node: 'judge',
	outcome: 'uncertain',
	reason: 'contact: the name is only similar',
	confidence: 0.62,
	output: {
		fields: [
			{
				field: 'contact',
				outcome: 'uncertain',
				confidence: 0.62,
				candidates: [
					{
						value: null,
						label: 'Muster Bäckerei',
						contradicted: true,
						sources: [{ signal: 'signal_llm', names: true }]
					},
					{
						value: 'c-musterverein',
						label: 'Jugendverein Muster e.V.',
						contradicted: false,
						sources: [{ signal: 'signal_neighbours', names: true, votes: 4, found: 5 }]
					}
				]
			}
		]
	},
	duration_ms: 12
};

const exchange = {
	run: 1,
	calls: [
		{
			system: 'You read one document.',
			user: 'Contacts: …',
			document: '',
			task: '',
			retry: null,
			request: '',
			images: [],
			answer: '{"contact": null}',
			read: null,
			model: 'qwen3:8b',
			input_tokens: 2318,
			output_tokens: 184,
			usage: { prompt_tokens: 2318, completion_tokens: 184 }
		}
	]
};

/** The log of doc-1 and the exchanges with a model of every node (none where not given), each
 * also as a route of its own, its files and its text; how it was read comes with the page, never
 * asked for here. */
function serve(log: unknown[] | Route, exchanges: Record<string, unknown[] | Route> = {}) {
	const nodes = Object.keys(NODE_LABELS);
	const route = (given: unknown[] | Route = []) =>
		typeof given === 'function' ? given : () => given;
	fetchMock = fakeApi({
		'GET /api/v1/documents/doc-1/log': route(log),
		'GET /api/v1/documents/doc-1/files': () => filesOf(),
		'GET /api/v1/documents/doc-1/text': () => ({
			text: 'Seite eins',
			offset: 0,
			total_length: 10,
			next_offset: null
		}),
		...Object.fromEntries(
			nodes.map((node) => [`GET /api/v1/documents/doc-1/exchanges/${node}`, route(exchanges[node])])
		)
	});
	vi.stubGlobal('fetch', fetchMock);
}

function show(props: Partial<Parameters<typeof render<typeof DocumentProcessing>>[1]> = {}) {
	return render(DocumentProcessing, {
		document,
		graph,
		manageable: true,
		onreprocess: vi.fn(),
		...props
	} as never);
}

/** Shows the view and lets it read twice what `slow` holds: as it opens and once a step ended. */
async function showTwice(slow: ReturnType<typeof held>): Promise<HTMLElement> {
	const send = streamEvents();
	onTestFinished(() => events.stop());
	const { container } = show();
	send('document.node_completed', {
		document_id: 'doc-1',
		node: 'judge',
		run: 1,
		outcome: 'uncertain'
	});
	await waitFor(() => expect(slow.asked).toBe(2));
	return container;
}

/** The card of `node`. */
function card(container: HTMLElement, node: string): HTMLElement {
	return container.querySelector(`button[data-node="${node}"]`) as HTMLElement;
}

/** Opens an info icon's box; it lies in a layer over the page, outside its column. */
async function openTip(button: HTMLElement): Promise<HTMLElement> {
	await userEvent.click(button);
	return waitFor(() => {
		const tip = globalThis.document.querySelector<HTMLElement>('[data-info-tip]');
		expect(tip).not.toBeNull();
		return tip!;
	});
}

beforeEach(() => {
	serve([proposed, judged], { signal_llm: [exchange] });
	goTo('/ui/documents/doc-1?tab=processing', { id: 'doc-1' });
	desktop.override(true);
	wideDesktop.override(true);
});

afterEach(() => {
	desktop.override(null);
	wideDesktop.override(null);
});

describe('DocumentProcessing', () => {
	it('tells at a glance where the run stands, with the band and the counts', async () => {
		show();
		const head = screen.getByRole('heading', { level: 2, name: m.run_review({ run: 1 }) });
		expect(head).toBeTruthy();
		expect(await screen.findByText(m.run_why_fields({ fields: m.field_contact() }))).toBeTruthy();
		// The way to the review in the document tab.
		const review = screen.getByRole('link', { name: m.run_to_review() });
		expect(review.getAttribute('href')).toBe('/ui/documents/doc-1?left=pages&right=form');
		const band = screen.getByRole('group', { name: new RegExp(m.run_band({ run: 1 })) });
		expect(band.getAttribute('aria-label')).toContain(`${m.node_judge()} ${m.outcome_uncertain()}`);
		const counts = screen.getByRole('list', { name: m.run_counts() });
		expect(counts.textContent).toContain(`5 ${m.run_count_done()}`);
		expect(counts.textContent).toContain(`1 ${m.run_count_uncertain()}`);
		expect(counts.textContent).toContain(`1 ${m.run_count_waiting_one()}`);
	});

	it.each([
		['one step', ['ocr'], m.run_count_running_one],
		['several steps', ['ocr', 'pages'], m.run_count_running]
	] as const)('counts %s at work', (_name, nodes, words) => {
		// The two forms are one word in English.
		const before = getLocale();
		onTestFinished(() => void setLocale(before, { reload: false }));
		setLocale('de', { reload: false });
		const working = nodes.map((node) => state(node, null, 'running'));
		show({ document: documentAt(1, 'processing', [state('receive', 'ok'), ...working]) });
		const counts = screen.getByRole('list', { name: m.run_counts() });
		expect(counts.textContent).toContain(`${nodes.length} ${words()}`);
	});

	it('names the steps in the band where they have the room, but none an earlier run did', async () => {
		vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(4000);
		const kept = ['receive', 'ocr', 'pages'] as const;
		serve([...kept.map((node) => logEntry(node)), logEntry('judge', 2)]);
		const { container } = show({ document: finishedRun() });
		await screen.findAllByText(new RegExp(m.log_from_run({ run: 1 })));
		const named = (node: string) =>
			container.querySelector(`[data-band-node="${node}"]`)?.textContent?.trim();
		expect(named('judge')).toContain(m.node_judge());
		expect(named('receive')).toBe('');
	});

	it('shows the steps in their phases and opens what keeps the run, as the log did', async () => {
		const { container } = show();
		expect(screen.getByRole('heading', { name: new RegExp(m.phase_recognise()) })).toBeTruthy();
		const model = card(container, 'signal_llm');
		// Durations without a space between number and unit.
		expect(model.textContent).toContain('6s');
		expect(
			await within(model).findByText(
				`${m.summary_from_to({ sender: 'Muster Bäckerei', recipient: 'Jane Doe' })} · Lohnabrechnung`
			)
		).toBeTruthy();
		const judge = card(container, 'judge');
		expect(judge.getAttribute('aria-expanded')).toBe('true');
		// A card without a finding is one line: still a finger tall on a phone.
		expect(judge.className.split(' ')).toContain('max-sm:min-h-11');
		const panel = container.querySelector('#step-details') as HTMLElement;
		expect(await within(panel).findByText('contact: the name is only similar')).toBeTruthy();
		expect(card(container, 'file').textContent).toContain(m.summary_file_waits());
	});

	it('opens and closes a step through the link', async () => {
		const { container } = show();
		await userEvent.click(card(container, 'signal_llm'));
		expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?tab=processing&step=signal_llm', {
			replace: true,
			reset: false
		});
		await waitFor(() =>
			expect(card(container, 'signal_llm').getAttribute('aria-expanded')).toBe('true')
		);
		await userEvent.click(screen.getByRole('button', { name: m.run_close_details() }));
		await waitFor(() => expect(container.querySelector('#step-details')).toBeNull());
		// The focus goes back to the step's card, the close button went with the panel.
		await waitFor(() => expect(window.document.activeElement).toBe(card(container, 'signal_llm')));
		// Closed is closed: the uncertain verdict does not open again by itself.
		expect(card(container, 'judge').getAttribute('aria-expanded')).toBe('false');
		expect(card(container, 'judge').getAttribute('aria-controls')).toBeNull();
	});

	it('lights up a step in the band and at its card together, and opens it from the band', async () => {
		const { container } = show();
		const band = screen.getByRole('group', { name: new RegExp(m.run_band({ run: 1 })) });
		const segment = within(band).getByRole('button', {
			name: new RegExp(`^${m.node_signal_llm()}`)
		});
		const reading = () => container.querySelector('[data-band-reading]')?.textContent ?? '';
		// Without a step lit, the reading line tells the run's span.
		expect(reading()).toContain(m.run_band_span({ run: 1, start: '§', end: '§' }).split('§')[0]);
		await userEvent.hover(segment);
		// The card lights up, the segment too while the others step back, a bracket spans it, and
		// the reading line tells its state, name, time and what it did; nothing grows.
		expect(card(container, 'signal_llm').hasAttribute('data-highlighted')).toBe(true);
		expect(segment.hasAttribute('data-lit')).toBe(true);
		expect(segment.className).not.toMatch(/scale-/);
		const others = within(band)
			.getAllByRole('button')
			.filter((other) => other !== segment);
		expect(others.every((other) => other.className.includes('opacity-35'))).toBe(true);
		await waitFor(() => expect(container.querySelector('[data-band-bracket]')).not.toBeNull());
		expect(reading()).toContain(m.outcome_ok());
		expect(reading()).toContain(`${m.node_signal_llm()} · 6s`);
		expect(reading()).toContain('Muster Bäckerei');
		expect(reading()).toContain('→');
		await userEvent.unhover(segment);
		expect(card(container, 'signal_llm').hasAttribute('data-highlighted')).toBe(false);
		expect(container.querySelector('[data-band-bracket]')).toBeNull();
		// Pointing at a card lights up its segment.
		await userEvent.hover(card(container, 'ocr'));
		const ocr = within(band).getByRole('button', { name: new RegExp(`^${m.node_ocr()}`) });
		expect(ocr.hasAttribute('data-lit')).toBe(true);
		await userEvent.unhover(card(container, 'ocr'));
		// A click on the segment opens the step as its card does.
		await userEvent.click(segment);
		expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?tab=processing&step=signal_llm', {
			replace: true,
			reset: false
		});
		await waitFor(() =>
			expect(card(container, 'signal_llm').getAttribute('aria-expanded')).toBe('true')
		);
		expect(segment.getAttribute('aria-expanded')).toBe('true');
	});

	it('tells the tokens behind the info icon and shows the prompt', async () => {
		const { container } = show();
		await userEvent.click(card(container, 'signal_llm'));
		const panel = await details(container);
		const tooltip = await openTip(
			await within(panel).findByRole('button', { name: m.tokens_details() })
		);
		expect(tooltip.textContent).toContain('2,318');
		// The run as a whole names its tokens too.
		expect(screen.getByText(m.log_tokens())).toBeTruthy();
		expect(panel.textContent).toMatch(/\d · qwen3:8b/);
		await userEvent.click(within(panel).getByRole('button', { name: m.prompt_open() }));
		expect(await screen.findByText('You read one document.')).toBeTruthy();
		await userEvent.keyboard('{Escape}');
	});

	it.each([
		['the log of before', () => [proposed, judged]],
		['an error', () => problem(500)]
	])('keeps the log read last when %s comes late', async (_name, late) => {
		const slow = held();
		serve(slow.route);
		const container = await showTwice(slow);
		const reason = 'contact: two of the same name';
		slow.answer([proposed, { ...judged, reason }], 1);
		// The step that waits for a person stands open.
		const panel = await details(container);
		await within(panel).findByText(reason, { exact: false });
		slow.answer(late(), 0);
		await settled();
		expect(within(panel).getByText(reason, { exact: false })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('keeps the prompts read last when those of before come late', async () => {
		const asked = (system: string) => ({ run: 1, calls: [{ ...exchange.calls[0], system }] });
		const slow = held();
		serve([proposed, judged], { signal_llm: slow.route });
		const container = await showTwice(slow);
		slow.answer([asked('You read it now.')], 1);
		slow.answer([asked('You read it before.')], 0);
		await settled();
		await userEvent.click(card(container, 'signal_llm'));
		const panel = await details(container);
		await userEvent.click(await within(panel).findByRole('button', { name: m.prompt_open() }));
		expect(await screen.findByText('You read it now.')).toBeTruthy();
		await userEvent.keyboard('{Escape}');
	});

	it('keeps a prompt it read before when it cannot be read anew', async () => {
		const exchanges = inTurn(
			() => [exchange],
			() => problem(500)
		);
		serve([proposed, judged], { signal_llm: exchanges });
		const send = streamEvents();
		onTestFinished(() => events.stop());
		const { container } = show();
		await settled(fetchMock);
		send('document.node_completed', { document_id: 'doc-1', node: 'judge', run: 1 });
		const read = () =>
			calls(fetchMock).filter((call) => call.endsWith('/exchanges/signal_llm')).length;
		await waitFor(() => expect(read()).toBe(2));
		await settled(fetchMock);
		await userEvent.click(card(container, 'signal_llm'));
		const panel = await details(container);
		expect(within(panel).getByRole('button', { name: m.prompt_open() })).toBeTruthy();
	});

	it('says that the log could not be read, and reads it again on request', async () => {
		serve(
			inTurn(
				() => problem(500, { detail: 'boom' }),
				() => [proposed, judged]
			)
		);
		const { container } = show();
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		const panel = await details(container);
		expect(await within(panel).findByText(judged.reason, { exact: false })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('shows the prompt of the run whose answer the verdict had, not a later one', async () => {
		const asked = (run: number, system: string) => ({
			run,
			calls: [{ ...exchange.calls[0], system }]
		});
		const second = { ...judged, run: 2, outcome: 'ok', reason: null };
		serve([proposed, judged, { ...proposed, run: 2 }, second], {
			signal_llm: [asked(1, 'You read run one.'), asked(2, 'You read run two.')]
		});
		const { container } = show({ document: finishedRun() });
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.log_run({ run: 1 })) })
		);
		await userEvent.click(card(container, 'judge'));
		const panel = await details(container);
		await userEvent.click(await within(panel).findByRole('button', { name: m.prompt_open() }));
		expect(await screen.findByText('You read run one.')).toBeTruthy();
		await userEvent.keyboard('{Escape}');
	});

	it.each([
		['offers', 'uncertain'],
		['offers no', 'ok']
	])('%s way to the filing question where the space is judged %s', async (_, outcome) => {
		const space = { field: 'space', outcome, confidence: 0.5, candidates: [] };
		serve([proposed, { ...judged, output: { fields: [...judged.output.fields, space] } }]);
		const { container } = show();
		// The verdict is in doubt, so its step stands open.
		const panel = await details(container);
		await settled();
		const link = () => within(panel).queryByRole('link', { name: m.processing_filing_link() });
		expect(link() !== null).toBe(outcome === 'uncertain');
		// It stands at the verdict, at no other step.
		await userEvent.click(card(container, 'signal_llm'));
		expect(within(panel).getByText('qwen3:8b', { exact: false })).toBeTruthy();
		expect(link()).toBeNull();
	});

	it('shows nothing of the document before while the next one is read', async () => {
		serve([proposed]);
		const view = show();
		await screen.findAllByText(/Lohnabrechnung/);
		vi.stubGlobal('fetch', fakeApi({}, noAnswer));
		await view.rerender({ document: { ...document, id: 'doc-2' } });
		expect(screen.queryByText(/Lohnabrechnung/)).toBeNull();
	});

	it('offers to process a document again, but none in the trash', async () => {
		const again = () => screen.queryAllByRole('button', { name: new RegExp(m.reprocess_title()) });
		const kept = show({ document: finishedRun() });
		await waitFor(() => expect(again().length).toBeGreaterThan(0));
		kept.unmount();
		show({ document: { ...finishedRun(), trash: trashOf() } });
		await settled(fetchMock);
		expect(again()).toHaveLength(0);
	});

	it('shows the log and the other prompts when one could not be read', async () => {
		serve([proposed, judged], { signal_llm: [exchange], ocr: () => problem(500) });
		const { container } = show();
		await userEvent.click(card(container, 'signal_llm'));
		const panel = await details(container);
		expect(await within(panel).findByRole('button', { name: m.prompt_open() })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('tells which signal named what, without a column of results on a desktop', async () => {
		show();
		const matrix = await screen.findByRole('table');
		expect(within(matrix).getByText('Muster Bäckerei')).toBeTruthy();
		expect(
			// The mark names the value too, and opens it on a click or a tap (not only on hover).
			within(matrix).getByRole('button', {
				name: (name) => name.startsWith(`${m.node_signal_llm()}: ${m.matrix_suggests()} – `)
			})
		).toBeTruthy();
		// The neighbours name MUSTERVEREIN without a proof in the text: another value, not against
		// it.
		expect(
			within(matrix).getByRole('button', {
				name: (name) => name.startsWith(`${m.node_signal_neighbours()}: ${m.matrix_other()} – `)
			})
		).toBeTruthy();
		expect(within(matrix).queryByText(m.matrix_chip_question())).toBeNull();
	});

	it('sets the runs above the steps on a laptop, so that the four columns keep the width', async () => {
		wideDesktop.override(false);
		const { container } = show();
		const runs = container.querySelector('#runs-heading') as HTMLElement;
		const steps = container.querySelector('#steps-heading') as HTMLElement;
		expect(runs.compareDocumentPosition(steps) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
		// The steps in their columns all the same: the details open in the panel below them.
		expect(card(container, 'judge').getAttribute('aria-controls')).toBe('step-details');
	});

	it('runs the steps down a line on a narrower screen, opening a step below its card', async () => {
		desktop.override(false);
		const { container } = show();
		const judge = card(container, 'judge');
		expect(judge.getAttribute('aria-controls')).toBe('step-details-judge');
		const panel = container.querySelector('#step-details-judge') as HTMLElement;
		expect(await within(panel).findByText('contact: the name is only similar')).toBeTruthy();
		// The matrix with a word for each value.
		expect(await screen.findByText(m.matrix_chip_question())).toBeTruthy();
	});

	it('shows one run at a time and tells what changed since the run before', async () => {
		// Run 2 started again at the verdict: the model's proposal is the one of run 1.
		const decided = (contact: string) => ({
			fields: [{ field: 'contact', outcome: 'ok', confidence: 1, value: contact }]
		});
		const first = { ...judged, output: decided('c-musterverein'), outcome: 'ok', reason: null };
		const second = { ...first, run: 2, output: decided('c-bakery') };
		const filed = { ...proposed, node: 'file', run: 2, output: {} };
		serve([proposed, first, second, filed]);
		const current = finishedRun();
		const { container } = show({ document: current });
		expect(screen.getByRole('heading', { level: 2, name: m.run_through({ run: 2 }) })).toBeTruthy();
		expect(await screen.findByText(new RegExp(m.run_since({ run: 1 })))).toBeTruthy();
		expect(
			within(card(container, 'signal_llm')).getByText(new RegExp(m.log_from_run({ run: 1 })))
		).toBeTruthy();
		const band = screen.getByRole('group', { name: new RegExp(m.run_band({ run: 2 })) });
		const segment = within(band).getByRole('button', { name: new RegExp(m.node_signal_llm()) });
		expect(segment.getAttribute('aria-label')).toContain(m.log_from_run({ run: 1 }));
		expect(screen.getByRole('list', { name: m.run_counts() }).textContent).toContain(
			`1 ${m.run_count_carried({ run: 1 })}`
		);
		const earlier = screen.getByRole('button', { name: new RegExp(m.log_run({ run: 1 })) });
		await userEvent.click(earlier);
		expect(earlier.getAttribute('aria-pressed')).toBe('true');
		expect(
			screen.getByRole('heading', { name: `${m.processing_steps()} · ${m.log_run({ run: 1 })}` })
		).toBeTruthy();
		expect(screen.queryByText(new RegExp(m.run_since({ run: 1 })))).toBeNull();
	});

	it.each([
		['a new run', { processing: { ...finishedRun().processing, run: 3 } }],
		['another document', { id: 'doc-2' }]
	])(
		'shows the current run again once %s comes after a look at an earlier one',
		async (_, next) => {
			serve([proposed, judged, { ...judged, run: 2, outcome: 'ok', reason: null }]);
			const view = show({ document: finishedRun() });
			const shown = (run: number) =>
				screen.queryByRole('heading', { name: `${m.processing_steps()} · ${m.log_run({ run })}` });
			await userEvent.click(
				await screen.findByRole('button', { name: new RegExp(m.log_run({ run: 1 })) })
			);
			expect(shown(1)).toBeTruthy();
			vi.stubGlobal('fetch', fakeApi({}, noAnswer));
			const document = { ...finishedRun(), ...next };
			await view.rerender({ document });
			expect(shown(document.processing.run)).toBeTruthy();
		}
	);

	it('ends the first run in the runs list as the document keeps it', async () => {
		desktop.override(true);
		// The log of run 1 stopped for review; the document keeps that its first run failed.
		const again = { ...judged, run: 2, outcome: 'ok', reason: null };
		serve([proposed, judged, again], { signal_llm: [exchange] });
		const runs = (first_lane: Document['first_lane']) => ({
			...document,
			first_lane,
			processing: { ...document.processing, run: 2 }
		});
		const first = () =>
			within(screen.getByRole('region', { name: m.log_runs() })).getByRole('button', {
				name: new RegExp(m.log_run({ run: 1 }))
			});

		const { unmount } = show({ document: runs('red') });
		expect(
			await screen.findByText(`${m.processing_steps()} · ${m.log_run({ run: 2 })}`)
		).toBeTruthy();
		await waitFor(() => expect(first().textContent).toContain(m.outcome_failed()));
		unmount();

		show({ document: runs(null) });
		await waitFor(() => expect(first().textContent).toContain(m.lane_yellow()));
	});

	it('asks no model for template fields Lekto computed beside a step', async () => {
		const read = logEntry('fields', 1, { model_version: 'qwen3:8b' });
		const computed = logEntry('fields', 1, {
			model_version: 'fields:template',
			started_at: '2026-10-13T09:15:00Z',
			input: { cause: 'intake', changed: [], source: null },
			output: { values: {}, empty: {} }
		});
		serve([proposed, judged, read, computed], { signal_llm: [exchange] });
		const { container } = show({ graph: [...graph, ...graphOf({ fields: ['judge'] })] });
		await userEvent.click(card(container, 'fields'));
		const panel = await details(container);
		// The fields the model read have their prompt; what Lekto computed beside them has none.
		await waitFor(() =>
			expect(within(panel).getAllByRole('button', { name: m.prompt_open() })).toHaveLength(1)
		);
	});

	it('tells the rules settled a step at its own entry, not at the fields computed beside it', async () => {
		const read = logEntry('fields', 1, { model_version: 'qwen3:8b', outcome: 'uncertain' });
		const computed = logEntry('fields', 1, {
			model_version: 'fields:template',
			started_at: '2026-10-13T09:15:00Z',
			input: { cause: 'intake', changed: [], source: null },
			output: { values: {}, empty: {} }
		});
		serve([proposed, { ...judged, outcome: 'ok', reason: null }, read, computed]);
		const filed = documentAt(1, 'completed', [
			...(['receive', 'ocr', 'pages', 'signal_llm', 'signal_neighbours', 'judge'] as const).map(
				(node) => state(node, 'ok')
			),
			state('fields', 'ok'),
			state('file', 'ok')
		]);
		const { container } = show({
			document: filed,
			graph: [...graph, ...graphOf({ fields: ['judge'] })]
		});
		await userEvent.click(card(container, 'fields'));
		const panel = await details(container);
		const said = await within(panel).findByText(m.processing_overruled_settled());
		expect(said.closest('[data-run]')?.textContent).toContain('qwen3:8b');
		expect(within(panel).getAllByText(m.processing_overruled_settled())).toHaveLength(1);
	});

	it('tells a step a person confirmed as it was', async () => {
		const confirmed = confirmedEntry('judge', 2, 'uncertain', 'u-john', {
			accepted: [],
			entered: ['contact'],
			kept: []
		});
		serve([proposed, judged, confirmed]);
		const current = finishedRun();
		current.contact_id = 'c-musterverein';
		const { container } = show({ document: current });
		const judge = card(container, 'judge');
		const name = m.space_named_someone();
		const said = m.summary_overruled_confirmed({ name });
		expect(await within(judge).findByText(said)).toBeTruthy();
		// In the band too, where a step that ended well by itself is "Done".
		const segment = container.querySelector('[data-band-node="judge"]')?.getAttribute('aria-label');
		expect(segment).toContain(said);
		expect(segment).not.toContain(m.outcome_ok());
		await userEvent.click(judge);
		const panel = await details(container);
		expect(within(panel).getByText(m.processing_overruled_confirmed({ name }))).toBeTruthy();
		// A person's confirmation has no prompt of its own.
		expect(within(panel).queryByRole('button', { name: m.prompt_open() })).toBeNull();
		// Which signal named what stays: the verdict the confirmation decided, decided by hand.
		const matrix = await screen.findByRole('table');
		expect(within(matrix).getByText('Jugendverein Muster e.V.')).toBeTruthy();
		expect(within(matrix).queryByRole('img', { name: m.matrix_open() })).toBeNull();
	});

	it('shows the verdict of a past run as it ended, not what the document holds now', async () => {
		const confirmed = confirmedEntry('judge', 2, 'uncertain', 'u-john', { entered: ['contact'] });
		serve([proposed, judged, confirmed, { ...judged, run: 3, outcome: 'ok', reason: null }]);
		const now = finishedRun();
		now.processing.run = 3;
		now.contact_id = 'c-musterverein';
		show({ document: now });
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.log_run({ run: 2 })) })
		);
		const matrix = await screen.findByRole('table');
		expect(within(matrix).getByRole('img', { name: m.matrix_open() })).toBeTruthy();
		expect(within(matrix).getByText('Muster Bäckerei')).toBeTruthy();
	});

	it('marks the poorly read pages of the text recognition, and leads from the text to it', async () => {
		const page = { words: 10, unsure: 0, content: null, content_unsure: null };
		const readings = [
			{ ...page, page: 1 },
			{ ...page, page: 2 }
		];
		serve([logEntry('ocr', 1, { output: { readings } }), logEntry('parse')]);
		const { container } = show({
			document: documentAt(1, 'completed', [state('ocr', 'ok'), state('parse', 'ok')]),
			graph: graphOf({ ocr: [], parse: ['ocr'] }),
			reading: {
				vision: false,
				asked: false,
				pages: readings.map((read) => ({ ...read, poor: read.page === 2 })),
				advice: null
			}
		});
		await userEvent.click(card(container, 'ocr'));
		const figure = (await screen.findByText(m.details_reading())).closest('figure')!;
		const poor = within(figure)
			.getAllByRole('listitem')
			.map((item) => item.textContent?.includes(m.details_poor()));
		expect(poor).toEqual([false, true]);
		await userEvent.click(card(container, 'parse'));
		const text = await screen.findByRole('link', { name: m.details_text_open() });
		expect(text.getAttribute('href')).toBe('/ui/documents/doc-1?left=text&right=form');
	});

	it('tells no times of a later run it cannot tell apart from an earlier one', async () => {
		// Run 2 without the log (a reader): receiving is run 1's, hours before the rest.
		const later = finishedRun({
			started_at: '2026-10-13T01:00:00Z',
			finished_at: '2026-10-13T01:00:01Z'
		});
		show({ document: later, manageable: false });
		const read = screen.getByRole('heading', { name: new RegExp(m.phase_read()) });
		expect(read.textContent).not.toMatch(/\d+(h|m|s)/);
		const band = screen.getByRole('group', { name: new RegExp(m.run_band({ run: 2 })) });
		expect(band.getAttribute('aria-label')).not.toMatch(/\d+h/);
	});

	it('ticks its clock only while a step is at work', async () => {
		const ticking = vi.spyOn(globalThis, 'setInterval');
		const clocks = () => ticking.mock.calls.filter(([, delay]) => delay === 1000).length;
		const finished = show();
		await waitFor(() => expect(fetchMock).toHaveBeenCalled());
		expect(clocks()).toBe(0); // nothing runs: no clock
		finished.unmount();
		show({
			document: documentAt(1, 'processing', [state('receive', 'ok'), state('ocr', null, 'running')])
		});
		await waitFor(() => expect(clocks()).toBe(1));
	});

	it('counts the seconds of the step at work', async () => {
		fakeTime();
		vi.setSystemTime('2026-10-13T09:14:42Z');
		const { container } = show({
			document: documentAt(1, 'processing', [state('receive', 'ok'), state('ocr', null, 'running')])
		});
		expect(card(container, 'ocr').textContent).toContain(formatDuration(20));
		await elapse(1000);
		expect(card(container, 'ocr').textContent).toContain(formatDuration(21));
	});

	it('shows only the states to someone who may not read the log', async () => {
		const { container } = show({ manageable: false });
		expect(fetchMock).not.toHaveBeenCalled();
		const panel = container.querySelector('#step-details') as HTMLElement;
		expect(within(panel).getByText(m.log_editors_only())).toBeTruthy();
		expect(screen.queryByRole('table')).toBeNull();
	});
});
