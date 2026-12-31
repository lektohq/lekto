// The tab "Classifier": the latest model, the next training, the accuracy over the models and
// the hit rate of each signal; training on request for admins.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { formatMoment, formatPercent } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import Page from './ClassifierTab.svelte';
import {
	fakeApi,
	problem,
	type Route,
	type Routes,
	held,
	inTurn,
	calls
} from '#lib/testing/api.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { settled } from '#lib/testing/time.ts';

let fetchMock: ReturnType<typeof fakeApi>;

const trained = {
	model: {
		number: 2,
		trained_at: '2026-10-13T12:00:00Z',
		examples: 1515,
		examples_until: '2026-10-13T11:00:00Z',
		classes: { contact: 80, document_type: 16, topic: 4, space: 3, tags: 9 },
		learned_identifiers: 42,
		accuracy: { tested: 303, contact: 0.91, document_type: 0.87 },
		method: 'scikit-learn 1.9.1 lekto-tfidf-logreg/1'
	},
	confirmed: 1520,
	since: 5,
	min_examples: 20,
	retrain_after: 25,
	thresholds: { contact: 0.65, document_type: 0.65, topic: 0.65, space: 0.8, tags: 0.8 }
};

const models = [
	{
		...trained.model,
		number: 1,
		examples: 900,
		accuracy: { tested: 180, contact: 0.8, document_type: 0.7 }
	},
	trained.model
];

const signals = {
	channels: ['api', 'web'],
	period: '12m',
	since: '2025-11-01T00:00:00Z',
	via: null,
	signals: [
		{ field: 'contact', signal: 'signal_llm', hits: 2, misses: 1, decided: 4 },
		{ field: 'contact', signal: 'signal_facts', hits: 1, misses: 0, decided: 4 },
		{ field: 'document_date', signal: 'signal_llm', hits: 3, misses: 1, decided: 4 }
	]
};

/** The classifier's endpoints, `status` its status; `more` before these. */
function serve(status: Route = () => trained, more: Routes = {}) {
	fetchMock = fakeApi({
		'GET /api/v1/classifier': status,
		'GET /api/v1/classifier/models': () => models,
		'GET /api/v1/automation/signals': () => signals,
		'POST /api/v1/classifier/train': () => undefined,
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	signIn('admin', { id: 'admin', username: 'admin' });
	serve();
});

afterEach(() => {
	events.stop();
	session.clear();
});

describe('the classifier tab', () => {
	it('shows what the model learned and trains on request', async () => {
		render(Page);
		expect(
			await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) })
		).toBeTruthy();
		expect(screen.getByText(m.classifier_class_identifiers())).toBeTruthy();
		expect(screen.getByText('42')).toBeTruthy();
		const accuracy = [m.field_contact(), m.field_document_type()].map((name) =>
			screen.getByRole('meter', { name }).getAttribute('aria-valuenow')
		);
		expect(accuracy).toEqual(['91', '87']);
		expect(screen.getByText(m.classifier_next_of({ needed: '25' }))).toBeTruthy();
		expect(screen.getByText(m.classifier_next_text({ number: 2 }))).toBeTruthy();
		expect(screen.getByText(m.classifier_thresholds())).toBeTruthy();
		const contact = m.classifier_threshold({
			field: m.field_contact(),
			threshold: formatPercent(0.65)
		});
		const space = m.classifier_threshold({ field: m.field_space(), threshold: formatPercent(0.8) });
		expect(screen.getByText(contact)).toBeTruthy();
		expect(screen.getByText(space)).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.classifier_train() }));
		expect(calls(fetchMock)).toContain('POST /api/v1/classifier/train');
	});

	it('says why it cannot train now, and can be asked again', async () => {
		const refused = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const queued = vi.spyOn(toast, 'success').mockImplementation(() => '');
		serve(undefined, {
			'POST /api/v1/classifier/train': inTurn(
				() => problem(500, { detail: 'boom' }),
				() => undefined
			)
		});
		render(Page);
		const train = await screen.findByRole('button', { name: m.classifier_train() });
		await userEvent.click(train);
		await waitFor(() => expect(refused).toHaveBeenCalledExactlyOnceWith('boom'));
		expect(queued).not.toHaveBeenCalled();
		await userEvent.click(train);
		await waitFor(() =>
			expect(queued).toHaveBeenCalledExactlyOnceWith(m.classifier_train_queued())
		);
	});

	it('asks the hit rates again, alone, for the decisions made over a token', async () => {
		render(Page);
		await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) });
		const [rates, ...more] = calls(fetchMock).filter((call) => call.includes('/signals'));
		expect(rates).not.toContain('via=');
		expect(more).toEqual([]);
		fetchMock.mockClear();
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_token() }));
		// The classifier is not asked again.
		await waitFor(() => expect(calls(fetchMock)).toHaveLength(1));
		expect(calls(fetchMock)[0]).toMatch(/^GET \/api\/v1\/automation\/signals\?.*via=token/);
	});

	it('shows a user the model without the training', async () => {
		signIn('user', { id: 'user', username: 'erika' });
		render(Page);
		expect(
			await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) })
		).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.classifier_train() })).toBeNull();
	});

	it('shows the new model once a training ended', async () => {
		const emit = streamEvents();
		let current: unknown = trained;
		serve(() => current);
		render(Page);
		expect(
			await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) })
		).toBeTruthy();

		current = { ...trained, model: { ...trained.model, number: 3 } };
		emit('classifier.trained', { number: 3 });
		expect(
			await screen.findByRole('heading', { name: m.classifier_model_title({ number: 3 }) })
		).toBeTruthy();
	});

	it('keeps the newest answer when an earlier one comes last', async () => {
		const emit = streamEvents();
		const newest = () => ({ ...trained, model: { ...trained.model, number: 3 } });
		const late = held();
		let asked = 0;
		const turns = inTurn(newest, late.route, newest);
		serve((request, url) => {
			asked += 1;
			return turns(request, url);
		});
		render(Page);
		await screen.findByRole('heading', { name: m.classifier_model_title({ number: 3 }) });
		emit('classifier.trained', { number: 3 }); // asked again: this answer waits
		await waitFor(() => expect(asked).toBe(2));
		emit('classifier.trained', { number: 3 }); // and again: this one comes first
		await waitFor(() => expect(asked).toBe(3));
		late.answer(trained);
		await settled();
		expect(
			screen.getByRole('heading', { name: m.classifier_model_title({ number: 3 }) })
		).toBeTruthy();
	});

	it('says so when the model could not be read anew: the one shown is the old one', async () => {
		const emit = streamEvents();
		let down = false;
		// Down, every endpoint fails.
		const or = (answer: unknown) => () => (down ? problem(500, { detail: 'boom' }) : answer);
		serve(or(trained), {
			'GET /api/v1/classifier/models': or(models),
			'GET /api/v1/automation/signals': or(signals)
		});
		render(Page);
		const model = () =>
			screen.getByRole('heading', { name: m.classifier_model_title({ number: 2 }) });
		await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) });
		down = true;
		emit('classifier.trained', { number: 3 });
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(model()).toBeTruthy();
	});

	it('shows the model where only the hit rates fail, and reads them again on request', async () => {
		let down = true;
		serve(undefined, {
			'GET /api/v1/automation/signals': () => (down ? problem(500, { detail: 'boom' }) : signals)
		});
		render(Page);
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		expect(
			screen.getByRole('heading', { name: m.classifier_model_title({ number: 2 }) })
		).toBeTruthy();
		expect(screen.getByRole('button', { name: m.classifier_train() })).toBeTruthy();
		// In the card of the hit rates.
		const card = alert.closest('section') as HTMLElement;
		expect(within(card).getByRole('heading', { name: m.classifier_signals_title() })).toBeTruthy();
		expect(within(card).queryByText(m.classifier_signals_none())).toBeNull();

		down = false;
		fetchMock.mockClear();
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		expect(await within(card).findByRole('table')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		// The classifier is not asked again.
		expect(calls(fetchMock)).toHaveLength(1);
	});

	it('draws the accuracy over the models, a line for each of the two', async () => {
		render(Page);
		const chart = await screen.findByRole('img', { name: m.classifier_history_label() });
		expect(screen.queryByText(m.classifier_history_none())).toBeNull();
		// Nothing is laid out here, so where they stand says little: each goes on from the first
		// model to the second, and is not flat.
		const lines = [...chart.querySelectorAll('path[stroke-width]')].map((line) =>
			(line.getAttribute('d')?.match(/-?\d+(?:\.\d+)?/g) ?? []).map(Number)
		);
		expect(lines.map((line) => line.length)).toEqual([4, 4]);
		for (const [x, y, nextX, nextY] of lines)
			expect([x === nextX, y === nextY]).toEqual([false, false]);
		const labels = [...chart.querySelectorAll('text')].map((label) => label.textContent?.trim());
		expect(labels).toEqual(
			expect.arrayContaining([0.7, 0.8, 0.9, 1].map((of) => formatPercent(of)))
		);
	});

	it('names the hit rates of the newest model beside the lines', async () => {
		render(Page);
		await screen.findByRole('img', { name: m.classifier_history_label() });
		const legend = (name: string) =>
			screen
				.getAllByText(name, { exact: false })
				.map((element) => element.textContent?.replace(/\s+/g, ' ').trim());
		expect(legend(m.field_contact())).toContain(`${m.field_contact()} ${formatPercent(0.91)}`);
		expect(legend(m.field_document_type())).toContain(
			`${m.field_document_type()} ${formatPercent(0.87)}`
		);
	});

	it('draws no accuracy over time from one model', async () => {
		serve(undefined, { 'GET /api/v1/classifier/models': () => [trained.model] });
		render(Page);
		expect(await screen.findByText(m.classifier_history_none())).toBeTruthy();
		expect(screen.queryByRole('img', { name: m.classifier_history_label() })).toBeNull();
	});

	it('fills the way to the next model no further than to its end', async () => {
		serve(() => ({ ...trained, since: 30 }));
		render(Page);
		const bar = await screen.findByRole('progressbar', { name: m.classifier_next_label() });
		expect(bar.getAttribute('aria-valuenow')).toBe('25');
		expect(screen.getByText('30')).toBeTruthy();
	});

	it('tells the hit rate of each signal and marks the best', async () => {
		render(Page);
		const table = await screen.findByRole('table');
		const rows = Array.from(table.querySelectorAll('tbody tr'));
		const llm = rows.find((row) => row.textContent?.includes(m.node_signal_llm()))!;
		expect(llm.textContent).toContain(m.classifier_signal_of({ count: '3', decided: '4' }));
		const best = (row: Element) =>
			within(row as HTMLElement).getAllByText(m.classifier_signal_best()).length;
		expect(best(llm)).toBe(1); // the date, it alone; not the contact, where the facts hit more
		const facts = rows.find((row) => row.textContent?.includes(m.node_signal_facts()))!;
		expect(best(facts)).toBe(1); // the contact: all hits
		// A screen reader reads the words, not "–".
		expect(within(facts as HTMLElement).getAllByText(m.classifier_signal_none())).toHaveLength(4);
	});

	it('says so when there is no classifier', async () => {
		const missing = () =>
			problem(503, { detail: 'no classifier is configured', code: 'classifier_not_configured' });
		serve(missing, {
			'GET /api/v1/classifier/models': missing
		});
		render(Page);
		expect(await screen.findByText(m.classifier_not_configured())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.classifier_train() })).toBeNull();
	});

	it('shows a failed load, not "not set up", for a 503 of a proxy, and the model once it answers', async () => {
		const emit = streamEvents();
		let down = true;
		serve(() =>
			down
				? new Response('Service Unavailable', {
						status: 503,
						headers: { 'content-type': 'text/plain' }
					})
				: trained
		);
		render(Page);
		expect(await screen.findByRole('button', { name: m.retry() })).toBeTruthy();
		expect(screen.queryByText(m.classifier_not_configured())).toBeNull();
		down = false;
		emit('classifier.trained', { number: 1 });
		expect(
			await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) })
		).toBeTruthy();
		expect(screen.queryByText(m.classifier_not_configured())).toBeNull();
	});

	it('shows the model again once a classifier that was missing answers', async () => {
		const emit = streamEvents();
		let missing = true;
		serve(() =>
			missing
				? problem(503, { detail: 'no classifier is configured', code: 'classifier_not_configured' })
				: trained
		);
		render(Page);
		expect(await screen.findByText(m.classifier_not_configured())).toBeTruthy();
		missing = false;
		emit('classifier.trained', { number: 1 });
		await waitFor(() => expect(screen.queryByText(m.classifier_not_configured())).toBeNull());
		expect(
			await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) })
		).toBeTruthy();
	});
});

describe('the accuracy over the models', () => {
	it('stands as text too, in a table below the chart, the latest first', async () => {
		serve(undefined, {
			'GET /api/v1/classifier/models': () => [
				...models,
				{
					...trained.model,
					number: 3,
					accuracy: { tested: 303, contact: 0.95, document_type: null }
				}
			]
		});
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.chart_as_table()) })
		);
		const head = await screen.findByRole('columnheader', {
			name: m.classifier_history_col_model()
		});
		const rows = within(head.closest('table')!).getAllByRole('row');
		expect(rows.map((row) => [...row.children].map((cell) => cell.textContent))).toEqual([
			[
				m.classifier_history_col_model(),
				m.classifier_history_col_examples(),
				m.field_contact(),
				m.field_document_type()
			],
			['Model 3', '1,515', '95%', '–'],
			['Model 2', '1,515', '91%', '87%'],
			['Model 1', '900', '80%', '70%']
		]);
	});
});

describe('the choice of decisions', () => {
	/** Hit rates of `decided` decisions, one row. */
	const rates = (decided: number) => ({
		...signals,
		signals: [{ field: 'contact', signal: 'signal_llm', hits: 2, misses: 1, decided }]
	});
	const counted = (decided: number) =>
		m.classifier_signal_of({ count: '3', decided: String(decided) });
	const pressed = (name: string) =>
		screen.getByRole('button', { name }).getAttribute('aria-pressed');

	it('shows the rates of the choice, not those of a reload asked before it', async () => {
		const emit = streamEvents();
		const reload = held();
		const all = inTurn(() => rates(400), reload.route);
		serve(undefined, {
			'GET /api/v1/automation/signals': (request, url) =>
				url.searchParams.get('via') === 'token' ? rates(7) : all(request, url)
		});
		render(Page);
		await screen.findByText(counted(400));
		emit('classifier.trained', { number: 2 }); // the tab loads again; its answer waits
		await waitFor(() => expect(reload.asked).toBe(1));
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_token() }));
		await screen.findByText(counted(7));
		reload.answer(rates(400)); // the reload's answer, for all decisions, comes last
		await settled();
		expect(pressed(m.decided_by_token())).toBe('true');
		expect(screen.getByText(counted(7))).toBeTruthy();
		expect(screen.queryByText(counted(400))).toBeNull();
	});

	it('says in their card that they could not be read, where a choice overtook the first', async () => {
		const first = held();
		serve(undefined, {
			'GET /api/v1/automation/signals': (_request, url) =>
				url.searchParams.get('via') === 'token' ? problem(500, { detail: 'boom' }) : first.route()
		});
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.decided_by_token() }));
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(pressed(m.decided_by_all())).toBe('true');
	});

	it('goes back to the choice it shows when another could not be read', async () => {
		serve(undefined, {
			'GET /api/v1/automation/signals': (_request, url) =>
				url.searchParams.get('via') === 'token' ? problem(500, { detail: 'boom' }) : rates(400)
		});
		render(Page);
		await screen.findByText(counted(400));
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_token() }));
		await waitFor(() => expect(pressed(m.decided_by_all())).toBe('true'));
		expect(pressed(m.decided_by_token())).toBe('false');
		expect(screen.getByText(counted(400))).toBeTruthy();
	});
});

describe('what the classifier tab says of the model', () => {
	const untrained = { ...trained, model: null, confirmed: 12, since: 3 };

	it('counts the way to the first model by the confirmed documents', async () => {
		serve(() => untrained, { 'GET /api/v1/classifier/models': () => [] });
		render(Page);
		const bar = await screen.findByRole('progressbar', { name: m.classifier_next_label() });
		expect([bar.getAttribute('aria-valuenow'), bar.getAttribute('aria-valuemax')]).toEqual([
			'12',
			'20'
		]);
		expect(screen.getByText('12')).toBeTruthy();
		expect(screen.getByText(m.classifier_next_of({ needed: '20' }))).toBeTruthy();
		expect(screen.getByText(m.classifier_first_text())).toBeTruthy();
	});

	it.each([
		[0, m.classifier_confirmed_total({ count: '0' })],
		[1, m.classifier_confirmed_total_one()],
		[2, m.classifier_confirmed_total({ count: '2' })]
	])('says how many documents are confirmed in all: %i', async (confirmed, said) => {
		serve(() => ({ ...untrained, confirmed }));
		render(Page);
		expect(await screen.findByText(said)).toBeTruthy();
	});

	it('says up to when its examples go, where that is known', async () => {
		const { unmount } = render(Page);
		const from = { date: formatMoment(trained.model.trained_at), examples: '1,515' };
		// 11:00 UTC, as a clock in Berlin shows it.
		const until = m.classifier_model_trained_until({ ...from, until: '10/13, 01:00 PM' });
		expect(await screen.findByText(until.replace(/\s/g, ' '))).toBeTruthy();
		unmount();
		serve(() => ({ ...trained, model: { ...trained.model, examples_until: null } }));
		render(Page);
		const plain = m.classifier_model_trained(from);
		expect(await screen.findByText(plain.replace(/\s/g, ' '))).toBeTruthy();
	});

	it('tells how many of each it knows', async () => {
		render(Page);
		await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) });
		const known = [
			m.classifier_class_contacts(),
			m.classifier_class_types(),
			m.classifier_class_topics(),
			m.classifier_class_tags(),
			m.classifier_class_spaces(),
			m.classifier_class_identifiers()
		].map((label) => screen.getByText(label).closest('[data-tone]')?.firstElementChild);
		expect(known.map((figure) => figure?.textContent)).toEqual(['80', '16', '4', '9', '3', '42']);
	});

	it('says so where no signal named a value in what was decided', async () => {
		serve(undefined, {
			'GET /api/v1/automation/signals': () => ({
				...signals,
				signals: [{ field: 'contact', signal: 'signal_llm', hits: 0, misses: 0, decided: 4 }]
			})
		});
		render(Page);
		expect(await screen.findByText(m.classifier_signals_none())).toBeTruthy();
		expect(screen.queryByRole('table')).toBeNull();
	});
});
