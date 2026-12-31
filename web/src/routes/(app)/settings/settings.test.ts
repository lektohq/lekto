// The settings: the account and its tabs; what the page loads first.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, holdReads, masterData, problem } from '#lib/testing/api.ts';
import { deviceOf } from '#lib/testing/browser.ts';
import { left } from '#lib/testing/layers.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import Page from './+page.svelte';
import { meOf, sessionOf } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { linkOf, profileOf } from '#lib/testing/users.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const ME = meOf({ user: { username: 'jane', display_name: 'Jane Doe' } });
const PROFILE = profileOf({ display_name: 'Jane Doe' });

describe('the settings', () => {
	beforeEach(() => {
		session.start(sessionOf(ME.user));
		goTo('/ui/settings');
	});

	afterEach(() => {
		session.clear();
	});

	it('shows the page once trying again succeeded', async () => {
		let down = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () =>
					down ? problem(500, { detail: 'boom' }) : { enabled: false, display_name: null }
			})
		);
		render(Page);
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		down = false;
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('navigation', { name: m.settings_tabs() })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		expect(screen.queryByText('boom')).toBeNull();
	});

	it('keeps the recovery codes, shown once, when the account cannot be read anew', async () => {
		let down = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () =>
					down ? problem(500) : { enabled: false, display_name: null },
				'POST /api/v1/auth/totp': () => ({
					secret: 'ABC',
					otpauth_uri: 'otpauth://totp/x?secret=ABC'
				}),
				'POST /api/v1/auth/totp/confirm': () => {
					down = true;
					return { recovery_codes: ['code-one', 'code-two'] };
				}
			})
		);
		goTo('/ui/settings?tab=sign-in');
		const user = userEvent.setup();
		render(Page);
		await user.click(await screen.findByRole('button', { name: m.totp_setup() }));
		let dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.password_current()), 'pw');
		await user.click(within(dialog).getByRole('button', { name: m.totp_setup() }));
		await left(dialog);
		await user.click(await screen.findByRole('button', { name: m.totp_confirm() }));
		dialog = await screen.findByRole('dialog', { name: m.totp_confirm() });
		await user.type(within(dialog).getByRole('textbox'), '123456');
		await user.click(within(dialog).getByRole('button', { name: m.totp_turn_on() }));
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.getByText(/code-one/)).toBeTruthy();
	});

	it('reads the account once after the profile was saved', async () => {
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/auth/me': () => ME,
			'GET /api/v1/auth/me/profile': () => PROFILE,
			'PATCH /api/v1/auth/me/profile': async (request) => ({
				...PROFILE,
				...((await request.json()) as object)
			}),
			'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null })
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		const name = await screen.findByLabelText(m.profile_display_name());
		await user.clear(name);
		await user.type(name, 'Jane M. Doe');
		const before = api.mock.calls.length;
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(session.user?.display_name).toBe('Jane Doe'));
		await settled();
		expect(
			calls(api)
				.slice(before)
				.filter((call) => call === 'GET /api/v1/auth/me')
		).toHaveLength(1);
	});

	it('holds the profile as saved when one comes back from the numbers at contacts', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'PATCH /api/v1/auth/me/profile': () => ({ ...PROFILE, display_name: 'Jane M. Doe' }),
				'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null })
			})
		);
		const user = userEvent.setup();
		render(Page);
		await user.type(await screen.findByLabelText(m.profile_display_name()), ' M.');
		await user.click(screen.getByRole('button', { name: m.save() }));
		await screen.findByDisplayValue('Jane M. Doe');
		goTo('/ui/settings?tab=identifiers');
		expect(await screen.findByRole('group', { name: m.numbers_source() })).toBeTruthy();
		expect(screen.queryByLabelText(m.profile_display_name())).toBeNull();
		goTo('/ui/settings?tab=profile');
		expect(await screen.findByDisplayValue('Jane M. Doe')).toBeTruthy();
	});

	it('says why linking an account failed, back from the provider', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' })
			})
		);
		goTo('/ui/settings?error=denied');
		render(Page);
		expect(await screen.findByText(m.oidc_error_denied())).toBeTruthy();
		// Beside the button to try it again.
		expect(await screen.findByRole('button', { name: m.oidc_link() })).toBeTruthy();
	});

	it.each([
		[
			'an iPhone, where the server names one',
			'iPhone',
			'https://www.icloud.com/shortcuts/muster',
			true
		],
		['an iPhone, where the server names none', 'iPhone', null, false],
		['another device', 'Android', 'https://www.icloud.com/shortcuts/muster', false]
	])('offers the shortcut above the tokens on %s: %s, %s', async (_, agent, link, offered) => {
		deviceOf(agent);
		const me = { ...ME, shortcut_url: link };
		session.shortcutUrl = link;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => me,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null }),
				'GET /api/v1/auth/tokens': () => []
			})
		);
		goTo('/ui/settings?tab=tokens');
		render(Page);
		expect(await screen.findByRole('button', { name: m.token_new() })).toBeTruthy();
		expect(screen.queryByText(m.apple_shortcut_title()) !== null).toBe(offered);
	});

	it('names the profile’s heading by its words alone, the hint beside it', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null })
			})
		);
		goTo('/ui/settings?tab=profile');
		render(Page);
		const heading = await screen.findByRole('heading', { name: m.profile_title() });
		// The hint's button stands beside the heading, not inside.
		expect(heading.querySelector('button')).toBeNull();
		expect(
			screen.getByRole('button', { name: m.hint_about({ name: m.profile_title() }) })
		).toBeTruthy();
	});

	it('ends the other sessions after a question, and says how many', async () => {
		const said = vi.spyOn(toast, 'success');
		const end = 'DELETE /api/v1/auth/sessions';
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/auth/me': () => ME,
			'GET /api/v1/auth/me/profile': () => PROFILE,
			'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null }),
			[end]: () => ({ ended: 2 })
		});
		vi.stubGlobal('fetch', api);
		goTo('/ui/settings?tab=sign-in');
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.sessions_end_others() }));
		const ask = await screen.findByRole('alertdialog');
		expect(calls(api)).not.toContain(end);
		await user.click(within(ask).getByRole('button', { name: m.sessions_end_others() }));
		await waitFor(() => expect(said).toHaveBeenCalledWith(m.sessions_ended({ count: '2' })));
		expect(calls(api)).toContain(end);
	});

	it('shows at once that the link to the provider is removed, before the account is read anew', async () => {
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/auth/me': () => ({ ...ME, linked_accounts: [linkOf()] }),
			'GET /api/v1/auth/me/profile': () => PROFILE,
			'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' }),
			'DELETE /api/v1/auth/oidc/link': () => ({ removed: 1 })
		});
		vi.stubGlobal('fetch', api);
		goTo('/ui/settings?tab=sign-in');
		const user = userEvent.setup();
		render(Page);
		await user.click(await screen.findByRole('button', { name: m.oidc_unlink() }));
		const ask = await screen.findByRole('alertdialog');
		holdReads(api);
		await user.click(within(ask).getByRole('button', { name: m.oidc_unlink() }));
		await left('alertdialog');
		expect(screen.getByText(m.oidc_not_linked())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.oidc_unlink() })).toBeNull();
	});

	it('links an account at the provider only with the password (M13 1-02)', async () => {
		const assign = vi.fn();
		vi.stubGlobal('location', { ...window.location, assign });
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' }),
				'POST /api/v1/auth/oidc/link': async (request) => {
					const body = (await request.json()) as { password: string };
					sent.push(body);
					return body.password === 'right'
						? { authorization_url: 'https://idp.example/authorize?state=s' }
						: problem(403, { detail: 'wrong password', code: 'wrong_password' });
				}
			})
		);
		goTo('/ui/settings?tab=sign-in');
		const user = userEvent.setup();
		render(Page);
		await user.click(await screen.findByRole('button', { name: m.oidc_link() }));
		const dialog = await screen.findByRole('dialog');
		const submit = within(dialog).getByRole('button', { name: m.oidc_link() });
		expect((submit as HTMLButtonElement).disabled).toBe(true);
		await user.type(within(dialog).getByLabelText(m.password_current()), 'wrong');
		await user.click(submit);
		await waitFor(() => expect(dialog.textContent).toContain(m.reason_wrong_password()));
		expect(assign).not.toHaveBeenCalled();
		const password = within(dialog).getByLabelText(m.password_current());
		await user.clear(password);
		await user.type(password, 'right');
		await user.click(submit);
		await waitFor(() =>
			expect(assign).toHaveBeenCalledWith('https://idp.example/authorize?state=s')
		);
		expect(sent).toEqual([{ password: 'wrong' }, { password: 'right' }]);
	});

	it('sends nobody to the identity provider who left the tab while it was asked for', async () => {
		const assign = vi.fn();
		vi.stubGlobal('location', { ...window.location, assign });
		const linking = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' }),
				'POST /api/v1/auth/oidc/link': linking.route
			})
		);
		goTo('/ui/settings?tab=sign-in');
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.oidc_link() }));
		const dialog = await screen.findByRole('dialog');
		await userEvent.type(within(dialog).getByLabelText(m.password_current()), 'right');
		await userEvent.click(within(dialog).getByRole('button', { name: m.oidc_link() }));
		await waitFor(() => expect(linking.asked).toBe(1));
		goTo('/ui/settings');
		linking.answer({ authorization_url: 'https://idp.example/authorize?state=s' });
		await settled();
		expect(assign).not.toHaveBeenCalled();
	});

	it('sends the browser to no address of the provider that is no web address', async () => {
		const assign = vi.fn();
		vi.stubGlobal('location', { ...window.location, assign });
		const said = vi.spyOn(toast, 'error').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' }),
				'POST /api/v1/auth/oidc/link': () => ({ authorization_url: 'javascript:alert(1)' })
			})
		);
		goTo('/ui/settings?tab=sign-in');
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.oidc_link() }));
		const dialog = await screen.findByRole('dialog');
		await userEvent.type(within(dialog).getByLabelText(m.password_current()), 'right');
		await userEvent.click(within(dialog).getByRole('button', { name: m.oidc_link() }));
		await waitFor(() => expect(said).toHaveBeenCalledExactlyOnceWith(m.oidc_link_bad_url()));
		expect(assign).not.toHaveBeenCalled();
	});

	it('neither links nor unlinks an account without a password, and says why', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ({ ...ME, has_password: false, linked_accounts: [linkOf()] }),
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' })
			})
		);
		goTo('/ui/settings?tab=sign-in');
		render(Page);
		expect(await screen.findByText(m.oidc_unlink_needs_password())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.oidc_link() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.oidc_unlink() })).toBeNull();
	});
});

describe('the switch of the shortcuts of one key', () => {
	beforeEach(() => {
		session.start(sessionOf(ME.user));
		goTo('/ui/settings?tab=profile');
	});

	afterEach(() => {
		session.clear();
		shortcutsDialog.open = false;
	});

	it('keeps the choice for the user and leads to all shortcuts', async () => {
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null }),
				'PUT /api/v1/auth/me/preferences': async (request) => {
					const body = await request.json();
					sent.push(body);
					return body;
				}
			})
		);
		const user = userEvent.setup();
		render(Page);
		const toggle = await screen.findByRole('switch', { name: m.settings_character_keys() });
		expect(toggle.getAttribute('aria-checked')).toBe('true');
		await user.click(toggle);
		await waitFor(() => expect(sent).toEqual([{ character_keys: false }]));
		expect(session.characterKeys).toBe(false);
		await user.click(screen.getByRole('button', { name: m.settings_shortcuts_show() }));
		expect(shortcutsDialog.open).toBe(true);
	});

	it("stands on a tablet, not in the phone's layout", async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/auth/me': () => ME,
				'GET /api/v1/auth/me/profile': () => PROFILE,
				'GET /api/v1/auth/oidc': () => ({ enabled: false, display_name: null })
			})
		);
		try {
			phone.override(true);
			const narrow = render(Page);
			await screen.findByDisplayValue('Jane Doe');
			expect(screen.queryByText(m.settings_shortcuts_title())).toBeNull();
			expect(screen.queryByRole('switch', { name: m.settings_character_keys() })).toBeNull();
			narrow.unmount();
			phone.override(false);
			render(Page);
			await screen.findByDisplayValue('Jane Doe');
			expect(screen.getByText(m.settings_shortcuts_title())).toBeTruthy();
			expect(screen.getByRole('switch', { name: m.settings_character_keys() })).toBeTruthy();
		} finally {
			phone.override(null);
		}
	});
});
