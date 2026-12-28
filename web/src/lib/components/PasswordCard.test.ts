import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, problem, sentTo } from '#lib/testing/api.ts';
import { sessionOf, signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { tokenOf } from '#lib/testing/users.ts';
import { tokens, tokensChanged } from '#lib/tokens.svelte.ts';
import PasswordCard from './PasswordCard.svelte';

const CHANGE = 'POST /api/v1/auth/password';
const TOKENS = 'GET /api/v1/auth/tokens';

/** The card for jane, who has a token, both passwords typed; `refused` answers in place of the
 * API the first times. */
async function typed(...refused: (() => Response)[]) {
	signIn('user', { id: 'jane', username: 'jane' });
	let kept = [tokenOf('upload', { name: 'Skript' })];
	const api = fakeApi({
		[TOKENS]: () => kept,
		[CHANGE]: async (request) => {
			const refusal = refused.shift();
			if (refusal) return refusal();
			if ((await request.json()).revoke_tokens) kept = [];
			return { ...sessionOf({ id: 'jane', username: 'jane' }), csrf_token: 'new' };
		}
	});
	vi.stubGlobal('fetch', api);
	tokensChanged();
	await tokens.load();
	const user = userEvent.setup();
	render(PasswordCard);
	await user.type(screen.getByLabelText(m.password_current()), 'old password');
	await user.type(screen.getByLabelText(m.password_new()), 'new password');
	const change = () => user.click(screen.getByRole('button', { name: m.password_change() }));
	return { api, user, change };
}

afterEach(() => session.clear());

describe('PasswordCard', () => {
	it('names the account a password manager keeps the new password for', () => {
		signIn('user', { id: 'erika', username: 'erika' });
		const { container } = render(PasswordCard);
		const form = container.querySelector('form')!;
		const account = form.querySelector<HTMLInputElement>('input[autocomplete="username"]');
		expect(account?.value).toBe('erika');
		expect(account?.hidden).toBe(true);
	});

	it.each([
		['the current one', m.password_current()],
		['the new one', m.password_new()]
	])('offers no change with %s alone', async (_, label) => {
		render(PasswordCard);
		const change = screen.getByRole<HTMLButtonElement>('button', { name: m.password_change() });
		await userEvent.type(screen.getByLabelText(label), 'some password');
		expect(change.disabled).toBe(true);
	});

	it('goes on with the session the change started, both fields empty again', async () => {
		const { change } = await typed();
		expect(session.csrfToken).not.toBe('new');
		await change();
		await waitFor(() => expect(session.csrfToken).toBe('new'));
		const fields = [m.password_current(), m.password_new()];
		expect(fields.map((name) => screen.getByLabelText<HTMLInputElement>(name).value)).toEqual([
			'',
			''
		]);
	});

	it('says at its field what is wrong there, anything else above the button', async () => {
		const { change } = await typed(
			() =>
				problem(422, {
					errors: [{ field: 'new_password', code: 'password_too_long', params: { max: 1000 } }]
				}),
			() => problem(403, { code: 'wrong_password' })
		);
		const field = screen.getByLabelText<HTMLInputElement>(m.password_new());
		await change();
		await waitFor(() => expect(field.getAttribute('aria-invalid')).toBe('true'));
		const said = document.getElementById(field.getAttribute('aria-describedby')!);
		expect(said?.textContent?.trim()).toBe(m.reason_password_too_long({ max: '1,000' }));
		expect(screen.getAllByRole('alert')).toEqual([said]);

		await change();
		await waitFor(() =>
			expect(screen.getByRole('alert').textContent).toContain(m.reason_wrong_password())
		);
		expect(field.hasAttribute('aria-invalid')).toBe(false);
		// Refused, what was typed stays.
		expect(field.value).toBe('new password');
	});

	it('leaves no token in the lists when it revokes them all', async () => {
		const { api, user, change } = await typed();
		expect(tokens.list).toHaveLength(1);
		await user.click(
			screen.getByRole('checkbox', {
				name: m.password_revoke_tokens(),
				description: m.password_revoke_tokens_hint()
			})
		);
		await change();
		await waitFor(() => expect(tokens.list).toEqual([]));
		expect(await sentTo(api, CHANGE)).toEqual({
			current_password: 'old password',
			new_password: 'new password',
			revoke_tokens: true
		});
		// What shows them asks again: another browser may have made one meanwhile.
		await tokens.load();
		expect(calls(api)).toEqual([TOKENS, CHANGE, TOKENS]);
	});

	it('leaves the tokens where they are without the tick', async () => {
		const { api, change } = await typed();
		await change();
		await waitFor(() => expect(calls(api)).toEqual([TOKENS, CHANGE]));
		await settled();
		expect((await sentTo(api, CHANGE)).revoke_tokens).toBe(false);
		await tokens.load();
		expect(tokens.list).toHaveLength(1);
		expect(calls(api)).toEqual([TOKENS, CHANGE]);
	});
});
