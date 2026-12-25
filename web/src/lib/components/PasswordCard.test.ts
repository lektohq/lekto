import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, sentTo } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { tokens, tokensChanged } from '#lib/tokens.svelte.ts';
import PasswordCard from './PasswordCard.svelte';

const CHANGE = 'POST /api/v1/auth/password';
const TOKENS = 'GET /api/v1/auth/tokens';

/** The card for jane, who has a token, both passwords typed. */
async function typed() {
	signIn('user', { id: 'jane', username: 'jane' });
	let kept = [{ id: 't1', name: 'Skript', scope: 'upload' }];
	const api = fakeApi({
		[TOKENS]: () => kept,
		[CHANGE]: async (request) => {
			if ((await request.json()).revoke_tokens) kept = [];
			return { user: session.user, csrf_token: 'new', expires_at: '2027-01-01T00:00:00Z' };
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

	it('leaves no token in the lists when it revokes them all', async () => {
		const { api, user, change } = await typed();
		expect(tokens.list).toHaveLength(1);
		await user.click(screen.getByLabelText(m.password_revoke_tokens()));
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
