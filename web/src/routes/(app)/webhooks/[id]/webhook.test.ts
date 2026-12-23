// The page of a webhook: its deliveries as a table with pages, by outcome and event. The frame it
// shares with the pages of the intake channels (problems, reading anew, delete) is tested once in
// `lib/channel-page.test.ts`.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { choose } from '#lib/testing/select.ts';
import Page from './+page.svelte';
import { webhookOf } from '#lib/testing/system.ts';

type Delivery = components['schemas']['DeliveryOut'];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const webhook = webhookOf();

const delivery = (changes: Partial<Delivery>): Delivery => ({
	id: 'd1',
	webhook_id: 'hook',
	event_id: 'e1',
	event_type: 'document.filed',
	document_id: 'doc1',
	attempt: 1,
	started_at: '2026-10-27T08:15:59Z',
	duration_ms: 48,
	outcome: 'delivered',
	status_code: 200,
	error: null,
	reason: null,
	next_attempt_at: null,
	document: { id: 'doc1', title: 'Stadtwerke – Abschlag' },
	document_hidden: false,
	...changes
});

const summary = {
	delivered: 72,
	retrying: 1,
	gave_up: 3,
	dropped: 1,
	event_types: ['document.filed', 'webhook.test'],
	kept_since: '2026-10-20T08:00:00Z'
};

// A page of the log; 77 entries in all unless said otherwise.
const page = (items: Delivery[], total = 77) => ({ items, total, next_offset: null });

function routes() {
	return fakeApi({
		'GET /api/v1/webhooks/hook': () => webhook,
		'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
		'GET /api/v1/webhooks/hook/deliveries': () =>
			page([
				delivery({}),
				delivery({
					id: 'd2',
					event_type: 'document.deleted',
					attempt: 6,
					outcome: 'gave_up',
					status_code: null,
					error: 'no answer within 10 seconds',
					document: null,
					document_hidden: true
				}),
				delivery({
					id: 'd3',
					event_type: 'webhook.test',
					document_id: null,
					document: null
				})
			])
	});
}

describe('the page of a webhook', () => {
	beforeEach(() => {
		signIn();
		goTo('/ui/webhooks/hook', { id: 'hook' });
	});

	afterEach(() => {
		session.clear();
		localStorage.clear();
	});

	it('switches the webhook in its head at once, and switching on clears its failures', async () => {
		const failing = {
			...webhook,
			active: false,
			failed_streak: 12,
			disabled_reason: { code: 'webhook_failing', params: {} }
		};
		const bodies: unknown[] = [];
		const api = fakeApi({
			'GET /api/v1/webhooks/hook': () => failing,
			'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
			'GET /api/v1/webhooks/hook/deliveries': () => page([], 0),
			'PATCH /api/v1/webhooks/hook': async (request) => {
				bodies.push(await request.json());
				return { ...webhook, active: true };
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const toggle = await screen.findByRole('switch', {
			name: m.webhook_switch_on({ name: 'Test' })
		});
		expect(screen.getByText(m.webhook_failing({ count: 12 }))).toBeTruthy();
		await userEvent.click(toggle);
		expect(
			await screen.findByRole('switch', { name: m.webhook_switch_off({ name: 'Test' }) })
		).toBeTruthy();
		expect(bodies).toEqual([{ active: true }]);
		expect(screen.queryByText(m.webhook_failing({ count: 12 }))).toBeNull();
	});

	it('stays with the webhook it shows when switching the one before answers late', async () => {
		const { promise, resolve } = Promise.withResolvers<unknown>();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhook,
				'PATCH /api/v1/webhooks/hook': () => promise,
				'GET /api/v1/webhooks/other': () => webhookOf({ id: 'other', name: 'Other' }),
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': () => page([], 0),
				'GET /api/v1/webhooks/other/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/other/deliveries': () => page([], 0)
			})
		);
		render(Page);
		await userEvent.click(
			await screen.findByRole('switch', { name: m.webhook_switch_off({ name: 'Test' }) })
		);
		goTo('/ui/webhooks/other', { id: 'other' });
		const other = m.webhook_switch_off({ name: 'Other' });
		await screen.findByRole('switch', { name: other });
		resolve({ ...webhook, active: false });
		// The switch is free again once the answer is there.
		await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('switch').disabled).toBe(false));
		expect(screen.getByRole('switch', { name: other })).toBeTruthy();
	});

	it('shows the deliveries with their documents, counted by outcome', async () => {
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(Page);
		const table = await screen.findByRole('table');
		const rows = within(table).getAllByRole('row');
		expect(within(rows[1]).getByText(m.event_filed())).toBeTruthy();
		expect(
			within(rows[1]).getByRole('button', {
				name: m.beam_open_named({ title: 'Stadtwerke – Abschlag' })
			})
		).toBeTruthy();
		expect(within(rows[2]).getByText(m.jobs_hidden_document())).toBeTruthy();
		expect(within(rows[2]).getByText(m.delivery_attempt({ attempt: 6 }))).toBeTruthy();
		expect(within(table).getByText('no answer within 10 seconds')).toBeTruthy();
		expect(within(table).getByText(m.event_test())).toBeTruthy();
		expect(
			screen.getByRole('button', { name: new RegExp(`^${m.delivery_view_problems()}`) }).textContent
		).toContain('5');
		expect(screen.getByText(/1 – 25 (von|of) 77/)).toBeTruthy();
		expect(calls(api)).toContain('GET /api/v1/webhooks/hook/deliveries?offset=0&limit=25');
	});

	it('narrows the deliveries to the problems and to one event', async () => {
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('table');
		await userEvent.click(
			screen.getByRole('button', { name: new RegExp(`^${m.delivery_view_problems()}`) })
		);
		await vi.waitFor(() =>
			expect(calls(api)).toContain(
				'GET /api/v1/webhooks/hook/deliveries?outcome=retrying&outcome=gave_up&outcome=dropped&offset=0&limit=25'
			)
		);
		await choose(
			userEvent.setup(),
			screen.getByRole('combobox', { name: m.delivery_event() }),
			'webhook.test'
		);
		await vi.waitFor(() =>
			expect(calls(api)).toContain(
				'GET /api/v1/webhooks/hook/deliveries/summary?event_type=webhook.test'
			)
		);
		expect(calls(api)).toContain(
			'GET /api/v1/webhooks/hook/deliveries?outcome=retrying&outcome=gave_up&outcome=dropped&event_type=webhook.test&offset=0&limit=25'
		);
	});

	it('shows a new secret with the webhook it was made for, though the page shows another', async () => {
		const other = webhookOf({ id: 'other', name: 'Archiv' });
		let answer: (made: unknown) => void = () => {};
		const api = fakeApi({
			...Object.fromEntries(
				[webhook, other].flatMap((each) => [
					[`GET /api/v1/webhooks/${each.id}`, () => each],
					[`GET /api/v1/webhooks/${each.id}/deliveries/summary`, () => summary],
					[`GET /api/v1/webhooks/${each.id}/deliveries`, () => page([], 0)]
				])
			),
			'POST /api/v1/webhooks/hook/secret': () => new Promise((resolve) => (answer = resolve))
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		const renew = m.webhook_renew({ name: 'Test' });
		await user.click(await screen.findByRole('button', { name: renew }));
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.webhook_renew_do() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/webhooks/hook/secret'));
		goTo('/ui/webhooks/other', { id: 'other' });
		await waitFor(() => expect(document.querySelector('h1')?.textContent).toContain('Archiv'));
		answer({ secret: 'whsec_beispiel' });
		const shown = await screen.findByRole('dialog', {
			name: m.webhook_secret_title({ name: 'Test' })
		});
		expect(within(shown).getByTestId('secret').textContent).toBe('whsec_beispiel');
	});

	it('says so when the choice leaves no delivery', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhook,
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': (_request, url) =>
					url.searchParams.has('outcome') ? page([], 0) : page([delivery({})], 1)
			})
		);
		render(Page);
		await screen.findByRole('table');
		await userEvent.click(
			screen.getByRole('button', { name: new RegExp(`^${m.delivery_view_problems()}`) })
		);
		expect(await screen.findByText(m.delivery_none_chosen())).toBeTruthy();
	});
});
