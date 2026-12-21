// The tab "Classifier": the latest model, the next training, the accuracy over the models and
// the hit rate of each signal; training on request for admins.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { formatPercent } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import Page from './ClassifierTab.svelte';
import { fakeApi, problem, type Route, type Routes } from '#lib/testing/api.ts';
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
		'POST /api/v1/classifier/train': () => new Response(null, { status: 202 }),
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
		const post = fetchMock.mock.calls.map((call) => call[0]).find((call) => call.method === 'POST');
		expect(new URL(post!.url).pathname).toBe('/api/v1/classifier/train');
	});

	it('asks the hit rates again, alone, for the decisions made over a token', async () => {
		render(Page);
		await screen.findByRole('heading', { name: m.classifier_model_title({ number: 2 }) });
		const asked = () =>
			fetchMock.mock.calls
				.map((call) => new URL(call[0].url))
				.filter((url) => url.pathname === '/api/v1/automation/signals');
		expect(asked()).toHaveLength(1);
		expect(asked()[0].searchParams.has('via')).toBe(false);
		const before = fetchMock.mock.calls.length;
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_token() }));
		await waitFor(() => expect(asked()).toHaveLength(2));
		expect(asked()[1].searchParams.get('via')).toBe('token');
		expect(fetchMock.mock.calls.length).toBe(before + 1); // the classifier is not asked again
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
		let first: (() => void) | null = null;
		let asked = 0;
		serve(async () => {
			const mine = ++asked;
			if (mine === 2) await new Promise<void>((resolve) => (first = resolve));
			return mine === 2 ? trained : { ...trained, model: { ...trained.model, number: 3 } };
		});
		render(Page);
		await screen.findByRole('heading', { name: m.classifier_model_title({ number: 3 }) });
		emit('classifier.trained', { number: 3 }); // asked again: this answer waits
		await waitFor(() => expect(asked).toBe(2));
		emit('classifier.trained', { number: 3 }); // and again: this one comes first
		await waitFor(() => expect(asked).toBe(3));
		first!();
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

	it('draws the accuracy over the models', async () => {
		render(Page);
		expect(await screen.findByRole('img', { name: m.classifier_history_label() })).toBeTruthy();
		expect(screen.queryByText(m.classifier_history_none())).toBeNull();
	});

	it('tells the hit rate of each signal and marks the best', async () => {
		render(Page);
		const table = await screen.findByRole('table');
		const rows = Array.from(table.querySelectorAll('tbody tr'));
		const llm = rows.find((row) => row.textContent?.includes(m.node_signal_llm()))!;
		expect(llm.textContent).toContain(m.classifier_signal_of({ count: '3', decided: '4' }));
		expect(llm.textContent).toContain(m.classifier_signal_best()); // the date: it alone
		const facts = rows.find((row) => row.textContent?.includes(m.node_signal_facts()))!;
		expect(facts.textContent).toContain(m.classifier_signal_best()); // the contact: all hits
		// A screen reader reads the words, not "–".
		expect(within(facts as HTMLElement).getAllByText(m.classifier_signal_none())).toHaveLength(4);
	});

	it('says so when there is no classifier', async () => {
		const missing = () =>
			problem(503, { detail: 'no classifier is configured', code: 'classifier_not_configured' });
		serve(missing, {
			'GET /api/v1/classifier/models': missing,
			'GET /api/v1/automation/signals': missing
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
		let release: (() => void) | null = null;
		let all = 0;
		serve(undefined, {
			'GET /api/v1/automation/signals': async (_request, url) => {
				if (url.searchParams.get('via') === 'token') return rates(7);
				all += 1;
				if (all === 2) await new Promise<void>((resolve) => (release = resolve));
				return rates(400);
			}
		});
		render(Page);
		await screen.findByText(counted(400));
		emit('classifier.trained', { number: 2 }); // the tab loads again; its answer waits
		await waitFor(() => expect(release).not.toBeNull());
		await userEvent.click(screen.getByRole('button', { name: m.decided_by_token() }));
		await screen.findByText(counted(7));
		release!(); // the reload's answer, for all decisions, comes last
		await settled();
		expect(pressed(m.decided_by_token())).toBe('true');
		expect(screen.getByText(counted(7))).toBeTruthy();
		expect(screen.queryByText(counted(400))).toBeNull();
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
