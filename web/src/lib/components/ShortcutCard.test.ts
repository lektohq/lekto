import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { SHORTCUT_NAME } from '#lib/apple-shortcut.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, inTurn, json, problem } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { tokensChanged } from '#lib/tokens.svelte.ts';
import ShortcutCard from './ShortcutCard.svelte';

function token(scope: 'read' | 'read_write' | 'upload', name = 't') {
	return {
		id: `id-${name}`,
		name,
		scope,
		created_at: '2026-11-06T10:00:00Z',
		expires_at: null,
		last_used_at: null
	};
}

const LINK = 'https://www.icloud.com/shortcuts/abc';

// The tokens are read once for all that show them (`lib/tokens.svelte.ts`): each test has its own.
beforeEach(() => tokensChanged());
afterEach(() => session.clear());

describe('ShortcutCard', () => {
	it('sets the shortcut up: a token that may only upload, then the token, the address and the link', async () => {
		const created: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/tokens': () => [token('read_write')],
				'POST /api/v1/auth/tokens': async (request) => {
					created.push(await request.json());
					return json({ ...token('upload', 'x'), token: 'lekto_secret' }, 201);
				}
			})
		);
		const user = userEvent.setup();
		render(ShortcutCard, { props: { device: 'iPhone', link: LINK } });
		await user.click(await screen.findByRole('button', { name: m.apple_shortcut_set_up() }));
		await screen.findByText('lekto_secret');
		expect(created).toEqual([
			{ name: m.apple_shortcut_token_name({ device: 'iPhone' }), scope: 'upload', expires_at: null }
		]);
		expect(screen.getByText(window.location.origin)).toBeTruthy();
		expect(screen.getByText(m.apple_shortcut_dialog_text({ name: SHORTCUT_NAME }))).toBeTruthy();
		const add = screen.getByRole('link', { name: m.apple_shortcut_add() });
		expect(add.getAttribute('href')).toBe(LINK);
	});

	it('says why it could not be set up, and can be tried again', async () => {
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/tokens': () => [],
				'POST /api/v1/auth/tokens': inTurn(
					() => problem(503, { detail: 'boom' }),
					() => json({ ...token('upload', 'x'), token: 'lekto_secret' }, 201)
				)
			})
		);
		const user = userEvent.setup();
		render(ShortcutCard, { props: { device: 'iPhone', link: LINK } });
		const start = await screen.findByRole('button', { name: m.apple_shortcut_set_up() });
		await user.click(start);
		await waitFor(() => expect(told).toHaveBeenCalledExactlyOnceWith('boom'));
		expect(screen.queryByRole('dialog')).toBeNull();
		await user.click(start);
		expect(await screen.findByText('lekto_secret')).toBeTruthy();
	});

	it('says it is set up once there is a token that may only upload', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/auth/tokens': () => [token('upload')] }));
		render(ShortcutCard, { props: { device: 'Mac', link: LINK } });
		await waitFor(() => expect(screen.getByText(m.apple_shortcut_ready())).toBeTruthy());
		expect(screen.getByRole('button', { name: m.apple_shortcut_another() })).toBeTruthy();
		expect(screen.getByText(m.apple_shortcut_finder_path({ name: SHORTCUT_NAME }))).toBeTruthy();
	});

	it('asks anew as it opens: its token may be gone since', async () => {
		signIn('user', { id: 'opening' });
		let there = [token('upload')];
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/auth/tokens': () => there }));
		const first = render(ShortcutCard, { props: { device: 'Mac', link: LINK } });
		expect(await screen.findByText(m.apple_shortcut_ready())).toBeTruthy();
		first.unmount();
		there = []; // revoked in another browser
		render(ShortcutCard, { props: { device: 'Mac', link: LINK } });
		await waitFor(() => expect(screen.queryByText(m.apple_shortcut_ready())).toBeNull());
		expect(screen.getByRole('button', { name: m.apple_shortcut_set_up() })).toBeTruthy();
	});
});
