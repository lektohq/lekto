import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { renderSVG } from 'uqr';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, held, json, noContent, problem, sentTo } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { settled } from '#lib/testing/time.ts';
import TotpCard from './TotpCard.svelte';

const SETUP = {
	secret: 'JBSWY3DPEHPK3PXP',
	otpauth_uri: 'otpauth://totp/Lekto:john?secret=JBSWY3DP'
};

// The password first: a session alone sets up no second factor of its own.
describe('TotpCard', () => {
	it('asks for the password before it shows the secret', async () => {
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/auth/totp': async (request) => {
					const body = (await request.json()) as { password: string };
					sent.push(body);
					return body.password === 'correct horse battery'
						? json(SETUP, 201)
						: problem(403, { detail: 'the current password is wrong', code: 'wrong_password' });
				}
			})
		);
		const user = userEvent.setup();
		render(TotpCard, { props: { enabled: false, hasPassword: true, onchanged: vi.fn() } });
		await user.click(screen.getByRole('button', { name: m.totp_setup() }));
		const dialog = await screen.findByRole('dialog', { name: m.totp_title() });
		const field = within(dialog).getByLabelText(m.password_current());
		await user.type(field, 'wrong');
		await user.click(within(dialog).getByRole('button', { name: m.totp_setup() }));
		await waitFor(() => expect(dialog.textContent).toContain(m.reason_wrong_password()));
		expect(screen.queryByText(SETUP.secret)).toBeNull();

		await user.clear(field);
		await user.type(field, 'correct horse battery');
		await user.click(within(dialog).getByRole('button', { name: m.totp_setup() }));
		expect((await screen.findByText(SETUP.secret)).textContent).toContain(SETUP.secret);
		expect(sent).toEqual([{ password: 'wrong' }, { password: 'correct horse battery' }]);
		await left(dialog);
		// The code took the place of the button: one reads on from the card's title, and after
		// "Cancel" the button has the focus again.
		const title = screen.getByRole('heading', { name: `${m.totp_title()} ${m.totp_off()}` });
		await waitFor(() => expect(document.activeElement).toBe(title));
		await user.click(screen.getByRole('button', { name: m.cancel() }));
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('button', { name: m.totp_setup() }))
		);
	});

	it('shows the secret no longer once a code confirmed it, but the recovery codes', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/auth/totp': () => json(SETUP, 201),
				'POST /api/v1/auth/totp/confirm': () => ({ recovery_codes: ['code-one', 'code-two'] })
			})
		);
		const user = userEvent.setup();
		const onchanged = vi.fn();
		render(TotpCard, { props: { enabled: false, hasPassword: true, onchanged } });
		await user.click(screen.getByRole('button', { name: m.totp_setup() }));
		let dialog = await screen.findByRole('dialog', { name: m.totp_title() });
		await user.type(within(dialog).getByLabelText(m.password_current()), 'correct horse battery');
		await user.click(within(dialog).getByRole('button', { name: m.totp_setup() }));
		await left(dialog);
		expect(await screen.findByText(SETUP.secret)).toBeTruthy();
		expect(onchanged).not.toHaveBeenCalled();

		await user.click(await screen.findByRole('button', { name: m.totp_confirm() }));
		dialog = await screen.findByRole('dialog', { name: m.totp_confirm() });
		await user.type(within(dialog).getByRole('textbox'), '123456');
		await user.click(within(dialog).getByRole('button', { name: m.totp_turn_on() }));
		expect((await screen.findByText(/code-one/)).textContent).toContain('code-two');
		expect(screen.queryByText(SETUP.secret)).toBeNull();
		expect(onchanged).toHaveBeenCalledOnce();
	});

	it('offers no setup to an account without a password, and says why', () => {
		vi.stubGlobal('fetch', fakeApi({}));
		render(TotpCard, { props: { enabled: false, hasPassword: false, onchanged: vi.fn() } });
		expect(screen.queryByRole('button', { name: m.totp_setup() })).toBeNull();
		expect(screen.getByText(m.totp_needs_password_hint())).toBeTruthy();
	});

	const CODES = { recovery_codes: ['code-one', 'code-two'] };
	const DISABLE = 'POST /api/v1/auth/totp/disable';
	const RENEW = 'POST /api/v1/auth/totp/recovery-codes';

	/** The card of an account with its second factor on. */
	function turnedOn() {
		const api = fakeApi({ [DISABLE]: () => noContent(), [RENEW]: () => CODES });
		vi.stubGlobal('fetch', api);
		const onchanged = vi.fn();
		const user = userEvent.setup();
		render(TotpCard, { props: { enabled: true, hasPassword: true, onchanged } });
		/** Opens the dialog of `button` and sends a code in it. */
		const send = async (button: string, title: string, submit: string) => {
			await user.click(screen.getByRole('button', { name: button }));
			const dialog = await screen.findByRole('dialog', { name: title });
			await user.type(within(dialog).getByRole('textbox'), '123 456');
			await user.click(within(dialog).getByRole('button', { name: submit }));
			await left(dialog);
		};
		return { api, user, onchanged, send };
	}

	it('turns the second factor off with a code', async () => {
		const { api, onchanged, send } = turnedOn();
		await send(m.totp_disable(), m.totp_disable(), m.totp_disable());
		expect(calls(api)).toEqual([DISABLE]);
		expect(await sentTo(api, DISABLE)).toEqual({ code: '123456' });
		expect(onchanged).toHaveBeenCalledOnce();
	});

	it('shows new recovery codes for a code, until they are put away', async () => {
		const { api, user, send } = turnedOn();
		await send(m.totp_renew_codes(), m.totp_new_codes(), m.totp_renew_codes());
		expect(calls(api)).toEqual([RENEW]);
		expect(await sentTo(api, RENEW)).toEqual({ code: '123456' });
		const shown = await screen.findByRole('dialog', { name: m.totp_codes_title() });
		expect(shown.textContent).toContain('code-one');
		expect(shown.textContent).toContain('code-two');
		// Not copied yet: it asks before it lets them go.
		await user.click(within(shown).getByRole('button', { name: m.secret_done() }));
		await left(shown);
		expect(screen.queryByText(/code-one/)).toBeNull();
	});

	it.each([
		['turned on', false, 'confirm', m.totp_confirm, m.totp_turn_on, m.totp_enabled],
		[
			'given new codes',
			true,
			'recovery-codes',
			m.totp_new_codes,
			m.totp_renew_codes,
			m.totp_codes_renewed
		]
	] as const)(
		'names the recovery codes nobody saw to who left before it was %s',
		async (_, enabled, path, title, submit, done) => {
			const late = held();
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'POST /api/v1/auth/totp': () => json(SETUP, 201),
					[`POST /api/v1/auth/totp/${path}`]: late.route
				})
			);
			const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
			const user = userEvent.setup();
			const onchanged = vi.fn();
			const view = render(TotpCard, { props: { enabled, hasPassword: true, onchanged } });
			if (!enabled) {
				await user.click(screen.getByRole('button', { name: m.totp_setup() }));
				const asked = await screen.findByRole('dialog', { name: m.totp_title() });
				await user.type(within(asked).getByLabelText(m.password_current()), 'correct horse');
				await user.click(within(asked).getByRole('button', { name: m.totp_setup() }));
				await left(asked);
			}
			await user.click(
				screen.getByRole('button', { name: enabled ? m.totp_renew_codes() : m.totp_confirm() })
			);
			const dialog = await screen.findByRole('dialog', { name: title() });
			await user.type(within(dialog).getByRole('textbox'), '123456');
			await user.click(within(dialog).getByRole('button', { name: submit() }));
			await waitFor(() => expect(late.asked).toBe(1));
			view.unmount();
			late.answer(CODES);
			await settled();
			expect(said).toHaveBeenCalledExactlyOnceWith(done(), {
				description: m.totp_codes_unseen()
			});
			// The page behind it learns that the second factor is on.
			expect(onchanged).toHaveBeenCalledTimes(enabled ? 0 : 1);
		}
	);

	it('draws the QR code of the address an authenticator app reads', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/auth/totp': () => json(SETUP, 201) }));
		const user = userEvent.setup();
		render(TotpCard, { props: { enabled: false, hasPassword: true, onchanged: vi.fn() } });
		await user.click(screen.getByRole('button', { name: m.totp_setup() }));
		const dialog = await screen.findByRole('dialog', { name: m.totp_title() });
		await user.type(within(dialog).getByLabelText(m.password_current()), 'correct horse battery');
		await user.click(within(dialog).getByRole('button', { name: m.totp_setup() }));
		const code = await screen.findByRole('img', { name: m.totp_qr_label() });
		const expected = document.createElement('div');
		expected.innerHTML = renderSVG(SETUP.otpauth_uri, { border: 2 });
		expect(code.querySelector('svg')?.innerHTML).toBe(expected.querySelector('svg')?.innerHTML);
	});
});
