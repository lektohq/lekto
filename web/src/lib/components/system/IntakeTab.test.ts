import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import {
	calls,
	fakeApi,
	holdReads,
	inTurn,
	noContent,
	held,
	problem,
	recording,
	type Sent
} from '#lib/testing/api.ts';
import { intakeFolderHref, mailboxHref } from '#lib/addresses.ts';
import { reasonText } from '#lib/reasons.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { left } from '#lib/testing/layers.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { signIn } from '#lib/testing/session.ts';
import IntakeTab from './IntakeTab.svelte';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const MAILBOX = mailboxOf({
	status: {
		last_attempt_at: '2026-11-05T09:00:00Z',
		last_success_at: '2026-11-05T09:00:00Z',
		mails: 3,
		documents: 4,
		skipped_at: '2026-11-05T09:00:00Z',
		skipped: reasonOf('mail_too_large', { subject: 'Fotos', size: 180, max: 134 })
	}
});

const FOLDER = folderOf({
	name: 'Scanner',
	status: {
		last_attempt_at: '2026-12-09T09:00:00Z',
		last_success_at: '2026-12-09T09:00:00Z',
		error: null,
		files: 2,
		documents: 2,
		file_failed_at: '2026-12-09T09:00:00Z',
		file_failed: reasonOf('folder_file_unreadable', { file: 'scan.pdf' })
	}
});

describe('IntakeTab', () => {
	beforeEach(() => {
		goTo('/ui/system?tab=intake');
		signIn('admin');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX],
				'GET /api/v1/intake-folders': () => [FOLDER]
			})
		);
	});

	afterEach(() => {
		session.clear();
	});

	it('shows the folders beside the mailboxes, with a file that could not be taken', async () => {
		render(IntakeTab);
		expect(await screen.findByText('Scanner')).toBeTruthy();
		expect(screen.getByText(m.folder_status_ok())).toBeTruthy();
		expect(screen.getByText(/scan\.pdf/)).toBeTruthy();
		expect(screen.getByRole('link', { name: m.folder_open({ name: 'Scanner' }) })).toBeTruthy();
		expect(screen.getByRole('button', { name: m.folder_new() })).toBeTruthy();
	});

	it('offers who manages the intake and is no admin a new mailbox, no new folder', async () => {
		signIn('user', { roles: ['manage:intake'] });
		render(IntakeTab);
		expect(await screen.findByText('Scanner')).toBeTruthy();
		expect(screen.getByRole('button', { name: m.mailbox_new() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.folder_new() })).toBeNull();
	});

	it('says once that signing in for a mailbox went well', async () => {
		const said = vi.spyOn(toast, 'success');
		goTo('/ui/system?tab=intake&signed_in=m1');
		render(IntakeTab);
		await waitFor(() => expect(said).toHaveBeenCalledExactlyOnceWith(m.mail_sign_in_done()));
		await waitFor(() => expect(testPage.url.search).toBe('?tab=intake'));
	});

	it('says why signing in for a mailbox failed', async () => {
		goTo('/ui/system?tab=intake&error=not_lasting');
		render(IntakeTab);
		expect(await screen.findByText(m.mail_sign_in_error_not_lasting())).toBeTruthy();
	});

	it('shows a mailbox nobody signed in for yet', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [
					mailboxOf({
						oauth: {
							provider: 'google',
							client_id: 'lekto',
							tenant: null,
							authorize_url: null,
							token_url: null,
							scopes: [],
							signed_in_at: null
						}
					})
				],
				'GET /api/v1/intake-folders': () => []
			})
		);
		render(IntakeTab);
		expect(await screen.findByText(m.mail_not_signed_in())).toBeTruthy();
	});

	it('shows a mail left out because it was too large', async () => {
		render(IntakeTab);
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		expect(screen.getByText(m.mail_status_ok())).toBeTruthy();
		expect(screen.getByText(/Fotos/)).toBeTruthy();
		expect(screen.getByText(/180/)).toBeTruthy();
	});

	it('lists the folders again without one deleted in its dialog', async () => {
		let gone = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX],
				'GET /api/v1/intake-folders': () => (gone ? [] : [FOLDER]),
				'GET /api/v1/users': () => [],
				[`DELETE /api/v1/intake-folders/${FOLDER.id}`]: () => {
					gone = true;
					return noContent();
				}
			})
		);
		render(IntakeTab);
		const user = userEvent.setup();
		await user.click(
			await screen.findByRole('button', { name: m.folder_edit_title({ name: 'Scanner' }) })
		);
		const dialog = await screen.findByRole('dialog');
		await user.click(
			within(dialog).getByRole('button', { name: m.folder_delete_title({ name: 'Scanner' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(screen.queryByText('Scanner')).toBeNull());
		expect(screen.getByText(m.folder_none())).toBeTruthy();
	});

	describe.each([
		{
			name: 'mailbox',
			api: '/api/v1/mailboxes',
			stored: MAILBOX,
			add: m.mailbox_new,
			edit: m.mailbox_edit_title,
			remove: m.mailbox_delete_title,
			fields: () => [
				[m.field_name(), 'Neu'],
				[m.mail_host(), 'imap.example.test'],
				[m.mail_username(), 'neu@example.test'],
				[m.mail_password(), 'geheim']
			]
		},
		{
			name: 'folder',
			api: '/api/v1/intake-folders',
			stored: FOLDER,
			add: m.folder_new,
			edit: m.folder_edit_title,
			remove: m.folder_delete_title,
			fields: () => [
				[m.field_name(), 'Neu'],
				[m.folder_path(), '/inbox/neu']
			]
		}
	])('while the list loads again, the dialog of a $name', (channel) => {
		const path = `${channel.api}/${channel.stored.id}`;
		const closed = async () => {
			await left('alertdialog');
			await left('dialog');
		};
		async function standing() {
			const api = fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX],
				'GET /api/v1/intake-folders': () => [FOLDER],
				'GET /api/v1/users': () => [],
				'GET /api/v1/document-types': () => [],
				[`POST ${channel.api}`]: () => channel.stored,
				[`PATCH ${path}`]: () => ({ ...channel.stored, name: 'Anders' }),
				[`DELETE ${path}`]: () => noContent()
			});
			vi.stubGlobal('fetch', api);
			render(IntakeTab);
			await screen.findByText(channel.stored.name);
			holdReads(api);
			return { api, user: userEvent.setup() };
		}

		it('is closed after a new one is made', async () => {
			const { api, user } = await standing();
			await user.click(screen.getByRole('button', { name: channel.add() }));
			const dialog = await screen.findByRole('dialog');
			for (const [label, value] of channel.fields()) {
				await user.type(within(dialog).getByLabelText(label), value);
			}
			await user.click(dialog.querySelector<HTMLButtonElement>('button[type="submit"]')!);
			await waitFor(() => expect(calls(api)).toContain(`POST ${channel.api}`));
			await closed();
		});

		it('is closed after a change, its row as saved, and after deleting, its row gone', async () => {
			const { user } = await standing();
			await user.click(
				screen.getByRole('button', { name: channel.edit({ name: channel.stored.name }) })
			);
			await user.click(await screen.findByRole('button', { name: m.save() }));
			await closed();
			await user.click(screen.getByRole('button', { name: channel.edit({ name: 'Anders' }) }));
			await user.click(
				await screen.findByRole('button', { name: channel.remove({ name: 'Anders' }) })
			);
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await closed();
			expect(screen.queryByText('Anders')).toBeNull();
			await waitFor(() =>
				expect(document.activeElement).toBe(screen.getByRole('button', { name: channel.add() }))
			);
		});
	});

	describe('while it is open', () => {
		const mailbox = (on: boolean) =>
			screen.findByRole('switch', {
				name: (on ? m.mailbox_switch_off : m.mailbox_switch_on)({ name: 'Haushalt' })
			});
		const folder = (on: boolean) =>
			screen.findByRole('switch', {
				name: (on ? m.folder_switch_off : m.folder_switch_on)({ name: 'Scanner' })
			});
		afterEach(() => events.stop());

		it('reads the mailboxes after a fetch, the folders after a run, and both after a break', async () => {
			const emit = streamEvents();
			const api = fakeApi({
				'GET /api/v1/mailboxes': inTurn(
					() => [MAILBOX],
					() => [{ ...MAILBOX, enabled: false }],
					() => [MAILBOX]
				),
				'GET /api/v1/intake-folders': inTurn(
					() => [FOLDER],
					() => [{ ...FOLDER, enabled: false }],
					() => [FOLDER]
				)
			});
			vi.stubGlobal('fetch', api);
			render(IntakeTab);
			expect(await mailbox(true)).toBeTruthy();
			expect(await folder(true)).toBeTruthy();
			FakeEventSource.last.onopen?.(); // the first: nothing passed unheard
			emit('mailbox.fetched', { mailbox_id: 'm1' });
			expect(await mailbox(false)).toBeTruthy();
			expect(await folder(true)).toBeTruthy();
			emit('intake_folder.scanned', { folder_id: 'f1' });
			expect(await folder(false)).toBeTruthy();
			expect(await mailbox(false)).toBeTruthy();
			FakeEventSource.last.onerror?.();
			FakeEventSource.last.onopen?.();
			expect(await mailbox(true)).toBeTruthy();
			expect(await folder(true)).toBeTruthy();
		});

		it('reads each list once when it opens, also where the stream broke before', async () => {
			streamEvents();
			FakeEventSource.last.onopen?.();
			FakeEventSource.last.onerror?.();
			FakeEventSource.last.onopen?.();
			const api = fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX],
				'GET /api/v1/intake-folders': () => [FOLDER]
			});
			vi.stubGlobal('fetch', api);
			render(IntakeTab);
			expect(await mailbox(true)).toBeTruthy();
			await settled();
			expect(calls(api)).toEqual(['GET /api/v1/mailboxes', 'GET /api/v1/intake-folders']);
		});

		it('keeps the rows below the problem when they cannot be read anew, and reads them on request', async () => {
			const emit = streamEvents();
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'GET /api/v1/mailboxes': () => [MAILBOX],
					'GET /api/v1/intake-folders': inTurn(
						() => [FOLDER],
						() => problem(500, { detail: 'boom' }),
						() => [{ ...FOLDER, enabled: false }]
					)
				})
			);
			render(IntakeTab);
			expect(await folder(true)).toBeTruthy();
			emit('intake_folder.scanned', { folder_id: 'f1' });
			expect((await screen.findByRole('alert')).textContent).toContain('boom');
			expect(await folder(true)).toBeTruthy();
			await userEvent.click(screen.getByRole('button', { name: m.retry() }));
			expect(await folder(false)).toBeTruthy();
			expect(screen.queryByRole('alert')).toBeNull();
		});
	});

	it('holds the switch of each channel until its own answer', async () => {
		const other = mailboxOf({ id: 'm2', name: 'Verein' });
		const slow = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX, other],
				'GET /api/v1/intake-folders': () => [],
				'PATCH /api/v1/mailboxes/m1': () => problem(500),
				'PATCH /api/v1/mailboxes/m2': slow.route
			})
		);
		const user = userEvent.setup();
		render(IntakeTab);
		const [first, second] = ['Haushalt', 'Verein'].map((name) => m.mailbox_switch_off({ name }));
		await user.click(await screen.findByRole('switch', { name: second }));
		await waitFor(() => expect(slow.asked).toBe(1));
		await user.click(screen.getByRole('switch', { name: first }));
		await waitFor(() => expect(isOff(screen.getByRole('switch', { name: first }))).toBe(false));
		expect(isOff(screen.getByRole('switch', { name: second }))).toBe(true);
		slow.answer({ ...other, enabled: false });
		const on = await screen.findByRole('switch', { name: m.mailbox_switch_on({ name: 'Verein' }) });
		await waitFor(() => expect(isOff(on)).toBe(false));
	});

	it('shows the answer of the newest load, not of the slowest', async () => {
		const reads = held();
		const api = fakeApi({
			'GET /api/v1/mailboxes': reads.route,
			'GET /api/v1/intake-folders': () => [],
			'GET /api/v1/users': () => [],
			'GET /api/v1/document-types': () => [],
			'DELETE /api/v1/mailboxes/m1': () => noContent(),
			'DELETE /api/v1/mailboxes/m2': () => noContent()
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(IntakeTab);
		const other = mailboxOf({ id: 'm2', name: 'Verein' });
		await waitFor(() => expect(reads.asked).toBe(1));
		reads.answer([MAILBOX, other]);
		for (const name of ['Haushalt', 'Verein']) {
			await user.click(await screen.findByRole('button', { name: m.mailbox_edit_title({ name }) }));
			await user.click(
				await screen.findByRole('button', { name: m.mailbox_delete_title({ name }) })
			);
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await left('alertdialog');
			await left('dialog');
		}
		await waitFor(() => expect(reads.asked).toBe(3));
		reads.answer([], 2);
		reads.answer([other], 1); // read before the second was deleted
		await settled();
		expect(screen.queryByText('Verein')).toBeNull();
	});
});

describe('the row of a channel', () => {
	const failed = reasonOf('folder_file_unreadable', { file: 'error.pdf' });
	const sent: Sent[] = [];

	beforeEach(() => {
		signIn('admin');
		sent.length = 0;
	});

	afterEach(() => {
		session.clear();
	});

	it.each([
		{
			channel: 'mailbox',
			api: '/api/v1/mailboxes',
			stored: MAILBOX,
			href: mailboxHref(MAILBOX.id),
			open: m.mailbox_open,
			on: m.mailbox_switch_on,
			off: m.mailbox_switch_off,
			failing: m.mail_status_failing
		},
		{
			channel: 'folder',
			api: '/api/v1/intake-folders',
			stored: FOLDER,
			href: intakeFolderHref(FOLDER.id),
			open: m.folder_open,
			on: m.folder_switch_on,
			off: m.folder_switch_off,
			failing: m.folder_status_failing
		}
	])('says why a $channel failed, leads to it and switches it', async (of) => {
		const { name } = of.stored;
		const stored = { ...of.stored, status: { ...of.stored.status, error: failed } };
		vi.stubGlobal(
			'fetch',
			fakeApi(
				recording(
					{
						'GET /api/v1/mailboxes': () => [],
						'GET /api/v1/intake-folders': () => [],
						[`GET ${of.api}`]: () => [stored],
						[`PATCH ${of.api}/${stored.id}`]: () => ({ ...stored, enabled: false })
					},
					sent
				)
			)
		);
		render(IntakeTab);
		const link = await screen.findByRole('link', { name: of.open({ name }) });
		expect(link.getAttribute('href')).toBe(of.href);
		expect(screen.getByText(reasonText(failed).replace(/\s/g, ' '))).toBeTruthy();
		expect(screen.getByText(of.failing()).innerHTML).toContain('lucide-octagon-x');
		await userEvent.click(screen.getByRole('switch', { name: of.off({ name }) }));
		expect(await screen.findByRole('switch', { name: of.on({ name }) })).toBeTruthy();
		expect(sent.find((call) => call.method === 'PATCH')?.body).toEqual({ enabled: false });
	});

	it('offers to try again where the folders could not be listed', async () => {
		let broken = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [],
				'GET /api/v1/intake-folders': () => (broken ? problem(500) : [FOLDER])
			})
		);
		render(IntakeTab);
		const retry = await screen.findByRole('button', { name: m.retry() });
		broken = false;
		await userEvent.click(retry);
		expect(await screen.findByText(FOLDER.name)).toBeTruthy();
	});

	it.each([
		['mailbox', m.mailbox_edit_title({ name: MAILBOX.name }), m.mailbox_new],
		['folder', m.folder_edit_title({ name: FOLDER.name }), m.folder_new]
	])('opens an empty dialog for a new %s after a stored one', async (_, edit, add) => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX],
				'GET /api/v1/intake-folders': () => [FOLDER],
				'GET /api/v1/users': () => [],
				'GET /api/v1/document-types': () => []
			})
		);
		const user = userEvent.setup();
		render(IntakeTab);
		await user.click(await screen.findByRole('button', { name: edit }));
		await user.click(await screen.findByRole('button', { name: m.cancel() }));
		await left('dialog');
		await user.click(screen.getByRole('button', { name: add() }));
		const dialog = await screen.findByRole('dialog', { name: add() });
		expect((within(dialog).getByLabelText(m.field_name()) as HTMLInputElement).value).toBe('');
	});
});
