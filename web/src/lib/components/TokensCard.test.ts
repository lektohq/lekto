import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { isoDayLocal } from '#lib/dates.ts';
import { formatDate, formatMoment, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { operationText } from '#lib/roles.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, holdReads, noContent } from '#lib/testing/api.ts';
import { typePartially } from '#lib/testing/date.ts';
import { left } from '#lib/testing/layers.ts';
import { choose, selectedValue } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { tokenOf } from '#lib/testing/users.ts';
import type { AdminRight } from '#lib/token-rights.ts';
import { tokensChanged } from '#lib/tokens.svelte.ts';
import TokensCard from './TokensCard.svelte';

const created: unknown[] = [];

beforeEach(() => {
	// The tokens are read once for all that show them (`lib/tokens.svelte.ts`).
	tokensChanged();
	created.length = 0;
	signIn('user', { id: 'jane', username: 'jane' });
	vi.stubGlobal(
		'fetch',
		fakeApi({
			'GET /api/v1/auth/tokens': () => [],
			'POST /api/v1/auth/tokens': async (request) => {
				created.push(await request.json());
				return { ...tokenOf('read', { name: 'Skript' }), token: 'lekto_secret' };
			}
		})
	);
});

afterEach(() => session.clear());

describe('TokensCard', () => {
	it('asks anew as it opens: another browser may have made or revoked one', async () => {
		const token = (id: string) => tokenOf('read', { id });
		let there = [token('Skript')];
		const api = fakeApi({ 'GET /api/v1/auth/tokens': () => there });
		vi.stubGlobal('fetch', api);
		const first = render(TokensCard);
		await screen.findByRole('button', { name: 'Skript' });
		first.unmount();
		there = [token('Kalender')];
		render(TokensCard);
		expect(await screen.findByRole('button', { name: 'Kalender' })).toBeTruthy();
		expect(screen.queryByRole('button', { name: 'Skript' })).toBeNull();
		expect(api).toHaveBeenCalledTimes(2);
	});

	it('marks what is missing when a new token is sent without it, its button active', async () => {
		const user = userEvent.setup();
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		const create = within(dialog).getByRole('button', { name: m.create() }) as HTMLButtonElement;
		expect(create.disabled).toBe(false);
		await user.click(create);
		expect(created).toEqual([]);
		expect(await within(dialog).findByText(m.form_invalid())).toBeTruthy();
		const name = within(dialog).getByLabelText(m.field_name());
		expect(name.getAttribute('aria-invalid')).toBe('true');
		expect(document.activeElement).toBe(name);
		await user.type(name, 'Skript');
		await user.click(create);
		expect(await screen.findByText('lekto_secret')).toBeTruthy();
		expect(created).toEqual([{ name: 'Skript', scope: 'read', expires_at: null }]);
	});

	it('makes no token without an end while its day is typed in part', async () => {
		const user = userEvent.setup();
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Skript');
		const day = within(dialog).getByLabelText(m.token_expires_on());
		await typePartially(day);
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		expect(created).toEqual([]);
		expect(day.getAttribute('aria-invalid')).toBe('true');
		await fireEvent.input(day, { target: { value: '2099-01-31' } });
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		await waitFor(() => expect(created).toHaveLength(1));
		// Through the end of that day in Berlin.
		expect(created).toMatchObject([{ expires_at: '2099-01-31T22:59:59.000Z' }]);
	});

	it('makes no token of own rights without one, and says so there', async () => {
		const user = userEvent.setup();
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Skript');
		await choose(user, within(dialog).getByLabelText(m.token_scope()), 'own');
		const create = within(dialog).getByRole('button', { name: m.create() });
		await user.click(create);
		const rights = within(dialog).getByRole('group', { name: m.token_rights() });
		expect((await within(rights).findByRole('alert')).textContent).toBe(m.token_rights_missing());
		expect(created).toEqual([]);

		const documents = within(rights).getByRole('group', { name: m.token_area_documents() });
		await user.click(within(documents).getByRole('checkbox', { name: m.token_verb_read() }));
		expect(within(rights).queryByRole('alert')).toBeNull();
		await user.click(create);
		await waitFor(() =>
			expect(created).toEqual([{ name: 'Skript', rights: ['documents:read'], expires_at: null }])
		);
	});

	it('gives a token no right that was ticked and unticked again', async () => {
		const user = userEvent.setup();
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Skript');
		await choose(user, within(dialog).getByLabelText(m.token_scope()), 'own');
		const documents = within(dialog).getByRole('group', { name: m.token_area_documents() });
		const [read, write] = [m.token_verb_read(), m.token_verb_write()].map((name) =>
			within(documents).getByRole<HTMLInputElement>('checkbox', { name })
		);
		await user.click(read);
		await user.click(write);
		await user.click(write);
		expect([read.checked, write.checked]).toEqual([true, false]);
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		await waitFor(() => expect(created).toMatchObject([{ rights: ['documents:read'] }]));
	});

	/** The dialog of a new token, named. */
	async function newToken() {
		const user = userEvent.setup();
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Skript');
		const scope = () => within(dialog).getByLabelText(m.token_scope());
		const create = () => user.click(within(dialog).getByRole('button', { name: m.create() }));
		return { user, dialog, scope, create };
	}

	const SCOPES: Record<components['schemas']['TokenScope'], () => string> = {
		read: m.token_scope_read,
		read_write: m.token_scope_read_write,
		upload: m.token_scope_upload
	};

	it.each(Object.entries(SCOPES))('gives the scope %s by its name', async (value, label) => {
		const { user, scope, create } = await newToken();
		await choose(user, scope(), label());
		await create();
		await waitFor(() =>
			expect(created).toEqual([{ name: 'Skript', scope: value, expires_at: null }])
		);
	});

	const ADMIN: Record<AdminRight, () => string> = {
		'admin:count_all': m.token_right_admin_count_all,
		'admin:documents_all': m.token_right_admin_documents_all,
		'admin:manage': m.token_right_admin_manage
	};

	it.each(Object.entries(ADMIN))('gives an admin’s token %s by its name', async (right, label) => {
		signIn('admin');
		const { user, dialog, scope, create } = await newToken();
		await choose(user, scope(), 'own');
		const admin = within(dialog).getByRole('group', { name: m.token_admin_rights() });
		await user.click(within(admin).getByRole('checkbox', { name: label() }));
		await create();
		await waitFor(() =>
			expect(created).toEqual([{ name: 'Skript', rights: [right], expires_at: null }])
		);
	});

	it('offers who is no admin no right of admins, in a new token and in one shown', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/auth/tokens': () => [tokenOf('read', { name: 'Kalender' })] })
		);
		const { user, dialog, scope } = await newToken();
		await choose(user, scope(), 'own');
		expect(within(dialog).queryByRole('group', { name: m.token_admin_rights() })).toBeNull();
		await user.keyboard('{Escape}');
		await user.click(await screen.findByRole('button', { name: m.unsaved_discard() }));
		await left(dialog);
		await user.click(screen.getByRole('button', { name: 'Kalender' }));
		await screen.findByRole('region', { name: new RegExp(`^${m.token_rights()}`) });
		expect(screen.queryByRole('region', { name: m.token_admin_rights() })).toBeNull();
	});

	it('shows an admin which rights of admins a token has', async () => {
		signIn('admin');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/tokens': () => [
					tokenOf('read', { name: 'Skript', scope: null, rights: ['admin:manage'] })
				]
			})
		);
		render(TokensCard);
		await userEvent.click(await screen.findByRole('button', { name: 'Skript' }));
		const section = await screen.findByRole('region', { name: m.token_admin_rights() });
		expect(
			within(section)
				.getAllByRole('listitem')
				.map((item) => item.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([
			`${m.token_right_admin_count_all()} ${m.token_right_not_held()}`,
			`${m.token_right_admin_documents_all()} ${m.token_right_not_held()}`,
			`${m.token_right_admin_manage()} ${m.token_right_held()}`
		]);
	});

	it('says of each token how it may be used, when it was and when it ends', async () => {
		const used = '2026-11-07T10:00:00Z';
		const ends = '2027-01-31T10:00:00Z';
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/tokens': () => [
					tokenOf('read', { name: 'Kalender', expires_at: ends }),
					tokenOf('upload', {
						name: 'Skript',
						scope: null,
						rights: ['documents:read', 'documents:write'],
						last_used_at: used
					})
				]
			})
		);
		render(TokensCard);
		const row = async (name: string) =>
			(await screen.findByRole('button', { name }))
				.closest('li')!
				.textContent?.replace(/\s+/g, ' ')
				.trim();
		expect(await row('Kalender')).toBe(
			`Kalender ${m.token_never_used()} · ${m.token_expires({
				time: formatDate(ends, { dateStyle: 'short' })
			})} ${m.token_scope_read()}`
		);
		expect(await row('Skript')).toBe(
			`Skript ${m.token_used({ time: formatMoment(used) })} · ${m.token_no_expiry()} ${m.token_scope_custom({ count: '2' })}`
		);
	});

	it('opens a new token empty again, its day today at the earliest', async () => {
		const { user, dialog, scope } = await newToken();
		await choose(user, scope(), 'own');
		const read = () =>
			within(
				screen.getByRole('group', { name: m.token_area_documents() })
			).getByRole<HTMLInputElement>('checkbox', { name: m.token_verb_read() });
		await user.click(read());
		const day = () => screen.getByLabelText<HTMLInputElement>(m.token_expires_on());
		expect(day().min).toBe(isoDayLocal(new Date()));
		await fireEvent.input(day(), { target: { value: '2099-01-31' } });
		await user.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await left(dialog);
		await user.click(screen.getByRole('button', { name: m.token_new() }));
		const again = await screen.findByRole('dialog');
		const chosen = within(again).getByLabelText(m.token_scope());
		expect(selectedValue(chosen)).toBe('read');
		expect(day().value).toBe('');
		await choose(user, chosen, 'own');
		expect(read().checked).toBe(false);
	});

	it('lists a new token behind its secret', async () => {
		const user = userEvent.setup();
		const made = tokenOf('read', { name: 'Skript' });
		const there: object[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/tokens': () => there,
				'POST /api/v1/auth/tokens': () => {
					there.push(made);
					return { ...made, token: 'lekto_secret' };
				}
			})
		);
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Skript');
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		expect(await screen.findByText('lekto_secret')).toBeTruthy();
		// Hidden from roles by the dialog above it.
		expect(await screen.findByRole('button', { name: 'Skript', hidden: true })).toBeTruthy();
	});

	it('names a new token nobody saw to who left meanwhile', async () => {
		const late = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/auth/tokens': () => [], 'POST /api/v1/auth/tokens': late.route })
		);
		const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		const user = userEvent.setup();
		const view = render(TokensCard);
		await user.click(await screen.findByRole('button', { name: m.token_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Skript');
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		await waitFor(() => expect(late.asked).toBe(1));
		view.unmount();
		late.answer({ ...tokenOf('read', { name: 'Skript' }), token: 'lekto_secret' });
		await settled();
		expect(said).toHaveBeenCalledExactlyOnceWith(m.token_created(), {
			description: m.token_unseen({ name: quoted('Skript') })
		});
	});

	describe('offers the rights of roles the user holds', () => {
		/** The rights of roles a new token of own rights offers. */
		async function offered(): Promise<string[]> {
			const user = userEvent.setup();
			render(TokensCard);
			await user.click(await screen.findByRole('button', { name: m.token_new() }));
			const dialog = await screen.findByRole('dialog');
			await choose(user, within(dialog).getByLabelText(m.token_scope()), 'own');
			const group = within(dialog).queryByRole('group', { name: m.token_role_rights() });
			return group
				? within(group)
						.getAllByRole('checkbox')
						.map((box) => box.closest('label')?.textContent?.trim() ?? '')
				: [];
		}

		it('only those, a neighbour of one held not among them', async () => {
			signIn('user', { roles: ['manage:contacts_create', 'manage:tags', 'manage:intake'] });
			expect(await offered()).toEqual([
				m.token_right_manage_contacts_create(),
				m.token_right_manage_tags_create(),
				m.token_right_manage_tags(),
				operationText('manage:intake')
			]);
		});

		it('none to who holds none', async () => {
			signIn('user');
			expect(await offered()).toEqual([]);
		});

		it('all to an admin', async () => {
			signIn('admin');
			const rights = await offered();
			expect(rights).toHaveLength(11);
			expect(rights).toContain(m.token_right_manage_tags_create());
			expect(rights).toContain(operationText('manage:system'));
		});

		it('lists the same in a token that is shown, held or not', async () => {
			signIn('user', { roles: ['manage:contacts_create', 'manage:system'] });
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'GET /api/v1/auth/tokens': () => [
						tokenOf('read', {
							name: 'Skript',
							scope: null,
							rights: ['manage:contacts_create', 'manage:tags']
						})
					]
				})
			);
			const user = userEvent.setup();
			render(TokensCard);
			await user.click(await screen.findByRole('button', { name: 'Skript' }));
			const section = await screen.findByRole('region', { name: m.token_role_rights() });
			const marks = within(section)
				.getAllByRole('listitem')
				.map((item) => item.textContent?.replace(/\s+/g, ' ').trim());
			expect(marks).toEqual([
				`${m.token_right_manage_contacts_create()} ${m.token_right_held()}`,
				`${operationText('manage:system')} ${m.token_right_not_held()}`
			]);
		});
	});

	it('takes a revoked token out at once, before the list is read again', async () => {
		const user = userEvent.setup();
		const api = fakeApi({
			'GET /api/v1/auth/tokens': () => [
				tokenOf('read', { id: 't1', name: 'Skript' }),
				tokenOf('read', { id: 't2', name: 'Kalender' })
			],
			'DELETE /api/v1/auth/tokens/t1': () => noContent()
		});
		vi.stubGlobal('fetch', api);
		tokensChanged();
		render(TokensCard);
		await user.click(await screen.findByRole('button', { name: 'Skript' }));
		await user.click(
			await screen.findByRole('button', { name: m.token_revoke_named({ name: 'Skript' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		holdReads(api);
		await user.click(within(ask).getByRole('button', { name: m.token_revoke() }));
		await left('dialog');
		expect(screen.queryByText('Skript')).toBeNull();
		expect(screen.getByText('Kalender')).toBeTruthy();
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('button', { name: m.token_new() }))
		);
	});
});
