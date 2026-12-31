// The page of a webhook: its deliveries as a table with pages, by outcome and event. The frame it
// shares with the pages of the intake channels (problems, reading anew, delete) is tested once in
// `lib/channel-page.test.ts`.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { signIn } from '#lib/testing/session.ts';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { choose } from '#lib/testing/select.ts';
import { elapse, elapseUntil, fakeTime, fixedDate, settled } from '#lib/testing/time.ts';
import { formatMoment, quoted } from '#lib/i18n.ts';
import Page from './+page.svelte';
import { webhookOf, deliveryOf } from '#lib/testing/system.ts';
import { left } from '#lib/testing/layers.ts';

type Delivery = components['schemas']['DeliveryOut'];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const webhook = webhookOf();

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
				deliveryOf(),
				deliveryOf({
					id: 'd2',
					event_type: 'document.deleted',
					attempt: 6,
					outcome: 'gave_up',
					status_code: null,
					error: 'no answer within 10 seconds',
					document: null,
					document_hidden: true
				}),
				deliveryOf({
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
		events.generation = 0;
		session.clear();
	});

	it('switches the webhook in its head at once, and switching on clears its failures', async () => {
		const failing = {
			...webhook,
			active: false,
			failed_streak: 12,
			disabled_reason: reasonOf('webhook_failing')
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

	it('keeps the switch as it is set when the webhook, asked for before, answers after it', async () => {
		const reads = held();
		const log = vi.fn(() => page([], 0));
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': reads.route,
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': log,
				'PATCH /api/v1/webhooks/hook': () => ({ ...webhook, active: false })
			})
		);
		render(Page);
		await waitFor(() => expect(reads.asked).toBe(1));
		reads.answer(webhook);
		const off = await screen.findByRole('switch', { name: m.webhook_switch_off({ name: 'Test' }) });
		events.generation += 1; // the stream is back: the page reads the webhook anew
		await waitFor(() => expect(reads.asked).toBe(2));
		await userEvent.click(off);
		await screen.findByRole('switch', { name: m.webhook_switch_on({ name: 'Test' }) });
		expect(log).toHaveBeenCalledTimes(1);
		reads.answer(webhook, 1);
		// Its log is read anew all the same.
		await waitFor(() => expect(log).toHaveBeenCalledTimes(2));
		expect(
			screen.getByRole('switch', { name: m.webhook_switch_on({ name: 'Test' }) })
		).toBeTruthy();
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
		await waitFor(() =>
			expect(calls(api)).toContain(
				'GET /api/v1/webhooks/hook/deliveries?outcome=retrying&outcome=gave_up&outcome=dropped&offset=0&limit=25'
			)
		);
		await choose(
			userEvent.setup(),
			screen.getByRole('combobox', { name: m.delivery_event() }),
			'webhook.test'
		);
		await waitFor(() =>
			expect(calls(api)).toContain(
				'GET /api/v1/webhooks/hook/deliveries/summary?event_type=webhook.test'
			)
		);
		expect(calls(api)).toContain(
			'GET /api/v1/webhooks/hook/deliveries?outcome=retrying&outcome=gave_up&outcome=dropped&event_type=webhook.test&offset=0&limit=25'
		);
	});

	it('sends a test request, and shows it in the log', async () => {
		const log = [deliveryOf()];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhook,
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': () => page(log, log.length),
				'POST /api/v1/webhooks/hook/test': () => {
					const test = { event_type: 'webhook.test', document_id: null, document: null };
					log.unshift(deliveryOf({ id: 'd2', ...test }));
					return log[0];
				}
			})
		);
		render(Page);
		const tests = () => within(screen.getByRole('table')).queryAllByText(m.event_test());
		await screen.findByRole('table');
		expect(tests()).toHaveLength(0);
		await userEvent.click(screen.getByRole('button', { name: m.webhook_test() }));
		await waitFor(() => expect(tests()).toHaveLength(1));
	});

	it('offers a new secret only to a webhook that signs', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhookOf({ signed: false }),
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': () => page([], 0)
			})
		);
		render(Page);
		expect(await screen.findByText(m.webhook_unsigned())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.webhook_renew({ name: 'Test' }) })).toBeNull();
	});

	it('shows a new secret with the webhook it was made for, though the page shows another', async () => {
		const other = webhookOf({ id: 'other', name: 'Archiv' });
		const secret = held();
		const api = fakeApi({
			...Object.fromEntries(
				[webhook, other].flatMap((each) => [
					[`GET /api/v1/webhooks/${each.id}`, () => each],
					[`GET /api/v1/webhooks/${each.id}/deliveries/summary`, () => summary],
					[`GET /api/v1/webhooks/${each.id}/deliveries`, () => page([], 0)]
				])
			),
			'POST /api/v1/webhooks/hook/secret': secret.route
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
		secret.answer({ ...webhook, secret: 'whsec_beispiel' });
		const shown = await screen.findByRole('dialog', {
			name: m.webhook_secret_title({ name: 'Test' })
		});
		expect(within(shown).getByTestId('secret').textContent).toBe('whsec_beispiel');
	});

	it('takes the question about the secret of the one before with it', async () => {
		const other = webhookOf({ id: 'other', name: 'Archiv' });
		vi.stubGlobal(
			'fetch',
			fakeApi(
				Object.fromEntries(
					[webhook, other].flatMap((each) => [
						[`GET /api/v1/webhooks/${each.id}`, () => each],
						[`GET /api/v1/webhooks/${each.id}/deliveries/summary`, () => summary],
						[`GET /api/v1/webhooks/${each.id}/deliveries`, () => page([], 0)]
					])
				)
			)
		);
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: m.webhook_renew({ name: webhook.name }) })
		);
		await screen.findByRole('alertdialog');
		goTo('/ui/webhooks/other', { id: 'other' });
		await waitFor(() => expect(document.querySelector('h1')?.textContent).toContain('Archiv'));
		await left('alertdialog');
	});

	it('names a new secret nobody saw to who left the page meanwhile', async () => {
		const secret = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhook,
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': () => page([], 0),
				'POST /api/v1/webhooks/hook/secret': secret.route
			})
		);
		const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		const user = userEvent.setup();
		const view = render(Page);
		await user.click(
			await screen.findByRole('button', { name: m.webhook_renew({ name: webhook.name }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.webhook_renew_do() }));
		await waitFor(() => expect(secret.asked).toBe(1));
		view.unmount();
		expect(said).not.toHaveBeenCalled();
		secret.answer({ ...webhook, secret: 'whsec_beispiel' });
		await settled();
		expect(said).toHaveBeenCalledExactlyOnceWith(m.webhook_renewed(), {
			description: m.webhook_secret_unseen({ names: quoted(webhook.name) })
		});
	});

	it('says until when the old secret holds, beside the new one and on the page', async () => {
		fixedDate('2026-12-24T10:00:00Z');
		const until = '2026-12-25T10:00:00Z';
		let shown = webhook;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => shown,
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': () => page([], 0),
				'POST /api/v1/webhooks/hook/secret': () => {
					shown = webhookOf({ previous_secret_valid_until: until });
					return { ...shown, secret: 'whsec_beispiel' };
				}
			})
		);
		const user = userEvent.setup();
		render(Page);
		await user.click(
			await screen.findByRole('button', { name: m.webhook_renew({ name: 'Test' }) })
		);
		const line = m.webhook_old_secret_until({ time: formatMoment(until) });
		expect(screen.queryByText(line)).toBeNull();
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.webhook_renew_do() }));
		const secret = await screen.findByRole('dialog', {
			name: m.webhook_secret_title({ name: 'Test' })
		});
		expect(within(secret).getByText(line)).toBeTruthy();
		await user.click(within(secret).getByRole('button', { name: m.secret_done() }));
		await left('dialog');
		expect(screen.getByText(line)).toBeTruthy();
	});

	it('says nothing of an old secret once it ended, also while the page stays open', async () => {
		fakeTime();
		vi.setSystemTime('2026-12-24T10:00:00Z');
		const until = '2026-12-24T10:05:00Z';
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhookOf({ previous_secret_valid_until: until }),
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': () => page([], 0)
			})
		);
		const line = m.webhook_old_secret_until({ time: formatMoment(until) });
		const { unmount } = render(Page);
		await elapseUntil(() => expect(screen.getByText(line)).toBeTruthy());
		await elapse(4 * 60_000);
		expect(screen.getByText(line)).toBeTruthy();
		await elapse(60_000);
		expect(screen.queryByText(line)).toBeNull();
		unmount();
		// The API names the moment also after it.
		render(Page);
		await elapseUntil(() => expect(screen.getByText(webhook.url)).toBeTruthy());
		expect(screen.queryByText(line)).toBeNull();
	});

	it('says so when the choice leaves no delivery', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/webhooks/hook': () => webhook,
				'GET /api/v1/webhooks/hook/deliveries/summary': () => summary,
				'GET /api/v1/webhooks/hook/deliveries': (_request, url) =>
					url.searchParams.has('outcome') ? page([], 0) : page([deliveryOf()], 1)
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
