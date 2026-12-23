// The page that changes a webhook: it loads the webhook its address names into the form, and
// keeps the form as it is while the event stream breaks.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { webhookOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const HOOK = '/api/v1/webhooks/hook';
const move = (id: string) => goTo(`/ui/webhooks/${id}/edit`, { id });
const name = () => screen.findByRole<HTMLInputElement>('textbox', { name: m.field_name() });

describe('the page that changes a webhook', () => {
	beforeEach(() => {
		signIn();
		move('hook');
	});

	afterEach(() => {
		events.generation = 0;
		session.clear();
	});

	it('loads the webhook when trying again after a problem', async () => {
		let down = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({ [`GET ${HOOK}`]: () => (down ? problem(503) : webhookOf({ name: 'Archiv' })) })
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
				'GET /api/v1/webhooks/other': () => new Promise(() => {})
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
