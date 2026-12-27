// The page that changes a webhook: it loads the webhook its address names into the form, and
// keeps the form as it is while the event stream breaks.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, problem, noAnswer } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { webhookOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import NewPage from '../../new/+page.svelte';
import Page from './+page.svelte';
import { goto } from '$app/navigation';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const HOOK = '/api/v1/webhooks/hook';
const move = (id: string) => goTo(`/ui/webhooks/${id}/edit`, { id });
const name = () => screen.findByRole<HTMLInputElement>('textbox', { name: m.field_name() });

describe('the page that changes a webhook', () => {
	beforeEach(() => {
		vi.mocked(goto).mockClear();
		signIn();
		move('hook');
	});

	afterEach(() => {
		events.generation = 0;
		session.clear();
	});

	it('leads to the webhook once its change is saved', async () => {
		const hook = webhookOf({ name: 'Archiv' });
		vi.stubGlobal('fetch', fakeApi({ [`GET ${HOOK}`]: () => hook, [`PATCH ${HOOK}`]: () => hook }));
		render(Page);
		await userEvent.type(await name(), ' neu');
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(goto).toHaveBeenCalledExactlyOnceWith('/ui/webhooks/hook'));
	});

	it('leads to a new webhook once it is made', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/webhooks': () =>
					Response.json({ ...webhookOf({ id: 'new' }), secret: null }, { status: 201 })
			})
		);
		render(NewPage);
		const user = userEvent.setup();
		await user.type(await name(), 'Archiv');
		await user.type(screen.getByRole('textbox', { name: m.webhook_url() }), 'http://ha.lan/hook');
		await user.click(screen.getByLabelText(m.webhook_signed()));
		await user.click(screen.getByRole('button', { name: m.create() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/webhooks/new'));
	});

	it('loads the webhook when trying again after a problem', async () => {
		let down = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({ [`GET ${HOOK}`]: () => (down ? problem(500) : webhookOf({ name: 'Archiv' })) })
		);
		render(Page);
		await screen.findByRole('alert');
		down = false;
		await userEvent.setup().click(screen.getByRole('button', { name: m.retry() }));
		expect((await name()).value).toBe('Archiv');
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it.each([404, 422])(
		'offers no retry for an address that names no webhook (%i), and leads to the list',
		async (status) => {
			vi.stubGlobal('fetch', fakeApi({ [`GET ${HOOK}`]: () => problem(status) }));
			render(Page);
			expect(await screen.findByText(m.webhook_not_found())).toBeTruthy();
			expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
			expect(screen.getByRole('link', { name: m.nav_webhooks() }).getAttribute('href')).toBe(
				'/ui/webhooks'
			);
		}
	);

	it.each([
		['the webhook', () => webhookOf({ name: 'Archiv' })],
		['a problem', () => problem(404)]
	])('drops a late answer for the webhook before: %s', async (_, late) => {
		const { promise, resolve } = Promise.withResolvers<unknown>();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				[`GET ${HOOK}`]: () => promise,
				'GET /api/v1/webhooks/other': () => webhookOf({ id: 'other', name: 'Büro' })
			})
		);
		render(Page);
		move('other');
		expect((await name()).value).toBe('Büro');
		resolve(late());
		await settled();
		expect((await name()).value).toBe('Büro');
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('shows no form of the webhook before while the next one loads', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				[`GET ${HOOK}`]: () => webhookOf({ name: 'Archiv' }),
				'GET /api/v1/webhooks/other': noAnswer
			})
		);
		render(Page);
		await name();
		move('other');
		await waitFor(() => expect(screen.queryByDisplayValue('Archiv')).toBeNull());
	});

	it('keeps what is typed after a break of the stream', async () => {
		const api = fakeApi({ [`GET ${HOOK}`]: () => webhookOf({ name: 'Archiv' }) });
		vi.stubGlobal('fetch', api);
		render(Page);
		await userEvent.setup().type(await name(), ' neu');
		events.generation += 1;
		await settled();
		expect((await name()).value).toBe('Archiv neu');
		await waitFor(() => expect(calls(api)).toEqual([`GET ${HOOK}`]));
	});
});
