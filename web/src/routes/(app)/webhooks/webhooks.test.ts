// The list of webhooks: a switch on each row that takes effect at once, like rules and mailboxes.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { openMenu } from '#lib/testing/layers.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, masterData } from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import Page from './+page.svelte';
import { userOf } from '#lib/testing/master-data.ts';
import { webhookOf } from '#lib/testing/system.ts';

const webhook = webhookOf({ name: 'Home Assistant' });

describe('the list of webhooks', () => {
	beforeEach(() => {
		signIn();
	});

	afterEach(() => {
		session.clear();
	});

	it('pauses a webhook from its row with a switch, not a badge', async () => {
		const bodies: unknown[] = [];
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/webhooks': () => [webhook],
			'PATCH /api/v1/webhooks/hook': async (request) => {
				bodies.push(await request.json());
				return { ...webhook, active: false };
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const toggle = await screen.findByRole('switch', {
			name: m.webhook_switch_off({ name: 'Home Assistant' })
		});
		expect(toggle.getAttribute('aria-checked')).toBe('true');
		await userEvent.click(toggle);
		const paused = await screen.findByRole('switch', {
			name: m.webhook_switch_on({ name: 'Home Assistant' })
		});
		expect(paused.getAttribute('aria-checked')).toBe('false');
		expect(calls(api)).toContain('PATCH /api/v1/webhooks/hook');
		expect(bodies).toEqual([{ active: false }]);
	});

	it('says of each webhook whether its calls are unsigned and why Lekto switched it off', async () => {
		const broken = webhookOf({
			id: 'other',
			name: 'Buchhaltung',
			signed: false,
			active: false,
			disabled_reason: reasonOf('webhook_failing'),
			failed_streak: 20
		});
		vi.stubGlobal(
			'fetch',
			fakeApi({ ...masterData(), 'GET /api/v1/webhooks': () => [webhook, broken] })
		);
		render(Page);
		const row = (await screen.findByText('Buchhaltung')).closest('li')!;
		expect(within(row).getByText(m.webhook_unsigned())).toBeTruthy();
		expect(within(row).getByText(m.webhook_failing({ count: '20' }))).toBeTruthy();
		const other = screen.getByText('Home Assistant').closest('li')!;
		expect(within(other).queryByText(m.webhook_unsigned())).toBeNull();
		expect(within(other).queryByText(m.webhook_failing({ count: '20' }))).toBeNull();
	});

	it('holds the switch of each webhook until its own answer', async () => {
		const other = webhookOf({ id: 'other', name: 'Buchhaltung' });
		const slow = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/webhooks': () => [webhook, other],
				'PATCH /api/v1/webhooks/hook': () => ({ ...webhook, active: false }),
				'PATCH /api/v1/webhooks/other': slow.route
			})
		);
		render(Page);
		const switchOf = (name: string) =>
			screen.findByRole('switch', {
				name: new RegExp(`^(${m.webhook_switch_off({ name })}|${m.webhook_switch_on({ name })})$`)
			});
		await userEvent.click(await switchOf('Buchhaltung'));
		await waitFor(() => expect(slow.asked).toBe(1));
		await userEvent.click(await switchOf('Home Assistant'));
		await screen.findByRole('switch', { name: m.webhook_switch_on({ name: 'Home Assistant' }) });
		await waitFor(async () => expect(isOff(await switchOf('Home Assistant'))).toBe(false));
		expect(isOff(await switchOf('Buchhaltung'))).toBe(true);
	});

	it('leads from no webhook to a new one', async () => {
		vi.stubGlobal('fetch', fakeApi({ ...masterData(), 'GET /api/v1/webhooks': () => [] }));
		render(Page);
		expect(await screen.findByText(m.webhook_none())).toBeTruthy();
		// In the head a menu (empty, or from a preset), in the note a link.
		expect(screen.getByRole('link', { name: m.webhook_new() })).toBeTruthy();
		await openMenu(screen.getByRole('button', { name: m.webhook_new() }));
		expect(await screen.findByRole('menuitem', { name: m.preset_new_empty() })).toBeTruthy();
		expect(screen.getByRole('menuitem', { name: m.preset_new_catalog() })).toBeTruthy();
		expect(screen.getByRole('menuitem', { name: m.preset_new_paste() })).toBeTruthy();
	});

	it('asks for the users only of an admin, who alone sees whose a webhook is', async () => {
		const other = webhookOf({ id: 'other', name: 'Buchhaltung', owner_id: 'erika' });
		const api = fakeApi({
			...masterData({ users: [userOf({ id: 'u1', username: 'john' }), userOf({ id: 'erika' })] }),
			'GET /api/v1/webhooks': () => (session.isAdmin ? [webhook, other] : [webhook])
		});
		vi.stubGlobal('fetch', api);
		const shown = render(Page);
		await screen.findByText('Home Assistant');
		expect(calls(api)).not.toContain('GET /api/v1/users');
		shown.unmount();
		signIn('admin');
		render(Page);
		const row = (await screen.findByText('Buchhaltung')).closest('li')!;
		expect(within(row).getByText('erika')).toBeTruthy();
		const own = screen.getByText('Home Assistant').closest('li')!;
		expect(within(own).queryByText('john')).toBeNull();
		expect(calls(api)).toContain('GET /api/v1/users');
	});
});
