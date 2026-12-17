// The list of webhooks: a switch on each row that takes effect at once, like rules and mailboxes.
import { fireEvent, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, masterData } from '#lib/testing/api.ts';
import Page from './+page.svelte';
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

	it('leads from no webhook to a new one', async () => {
		vi.stubGlobal('fetch', fakeApi({ ...masterData(), 'GET /api/v1/webhooks': () => [] }));
		render(Page);
		expect(await screen.findByText(m.webhook_none())).toBeTruthy();
		// In the head a menu (empty, or from a preset), in the note a link.
		expect(screen.getByRole('link', { name: m.webhook_new() })).toBeTruthy();
		await fireEvent.pointerDown(screen.getByRole('button', { name: m.webhook_new() }), {
			button: 0,
			pointerType: 'mouse'
		});
		expect(await screen.findByRole('menuitem', { name: m.preset_new_empty() })).toBeTruthy();
		expect(screen.getByRole('menuitem', { name: m.preset_new_catalog() })).toBeTruthy();
		expect(screen.getByRole('menuitem', { name: m.preset_new_paste() })).toBeTruthy();
	});

	it('asks for the users only of an admin, who alone sees whose a webhook is', async () => {
		const api = fakeApi({ ...masterData(), 'GET /api/v1/webhooks': () => [webhook] });
		vi.stubGlobal('fetch', api);
		const shown = render(Page);
		await screen.findByText('Home Assistant');
		expect(calls(api)).not.toContain('GET /api/v1/users');
		shown.unmount();
		signIn('admin');
		render(Page);
		await screen.findByText('Home Assistant');
		expect(calls(api)).toContain('GET /api/v1/users');
	});
});
