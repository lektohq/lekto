// The page of a mail rule and of a folder rule and their dry run, once for both channels.
import { cleanup, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import type { Component } from 'svelte';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { reasonText } from '#lib/reasons.ts';
import { session } from '#lib/session.svelte.ts';
import {
	calls,
	fakeApi,
	held,
	noContent,
	notFound,
	problem,
	type Routes,
	sentTo
} from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { documentTypeOf, intakeSpaceOf } from '#lib/testing/master-data.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { selectedValue } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import FolderApply from './folder/[id]/apply/+page.svelte';
import FolderEdit from './folder/[id]/edit/+page.svelte';
import FolderNew from './folder/new/+page.svelte';
import FolderPage from './folder/[id]/+page.svelte';
import MailApply from './mail/[id]/apply/+page.svelte';
import MailEdit from './mail/[id]/edit/+page.svelte';
import MailNew from './mail/new/+page.svelte';
import MailPage from './mail/[id]/+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

interface Channel {
	name: string;
	Page: Component;
	Apply: Component;
	Edit: Component;
	New: Component;
	/** The path of the rules of the channel in the UI and in the API. */
	path: string;
	api: string;
	/** What it says when the rule is not there. */
	missing: () => string;
	rule: Record<string, unknown>;
	/** What the API serves besides the rule, the users and the spaces. */
	serves: Routes;
	/** The id of the channel the rule belongs to, the label of its field and its badge. */
	place: { id: string; label: string };
	badge: string;
	/** What its only condition names. */
	condition: RegExp;
	/** One item of the dry run, and the text its row opens with. */
	item: (changes: Record<string, unknown>) => Record<string, unknown>;
	title: string;
	/** What the dry run says when the rule takes the one item there is not. */
	nothingOne: () => string;
	/** What the toast says when the rule switched on takes one waiting item. */
	takesOne: () => string;
	/** What the toast says when it takes more than one. */
	takesMany: (count: string) => string;
	/** What the dry run says when the channel has no items yet. */
	none: () => string;
}

const STORED = {
	id: 'r1',
	priority: 1,
	user_id: 'u1',
	space_id: null,
	enabled: false,
	disabled_reason: null,
	created_at: '2026-11-04T10:00:00Z',
	updated_at: '2026-11-04T10:00:00Z'
};

const ITEM = {
	id: 'i1',
	matches: true,
	decider: 'rule',
	rule: 'Strom',
	rule_id: 'r1',
	waiting: true
};

const CHANNELS: Channel[] = [
	{
		name: 'mail',
		Page: MailPage,
		Apply: MailApply,
		Edit: MailEdit,
		New: MailNew,
		path: 'mail',
		api: 'mail-rules',
		missing: () => m.mail_rule_not_found(),
		rule: {
			...STORED,
			mailbox_id: 'm1',
			name: 'Strom',
			conditions: {
				all: [{ field: 'sender', op: 'ends_with', value: '@stadtwerke.example' }],
				not: false
			},
			parts: 'all',
			text_type_id: null,
			after: []
		},
		serves: {
			'GET /api/v1/mailboxes': () => [mailboxOf()],
			'GET /api/v1/document-types': () => []
		},
		place: { id: 'm1', label: m.mail_rule_mailbox() },
		badge: m.mail_rules_mailbox({ name: 'Haushalt' }),
		condition: /@stadtwerke\.example/,
		item: (changes) => ({
			...ITEM,
			subject: 'Abschlag Dezember',
			sender: 'rechnung@stadtwerke.example',
			folder: 'INBOX',
			sent_at: null,
			arrived_at: '2026-12-01T08:00:00Z',
			attachments: ['abschlag.pdf'],
			outcome: 'no_rule',
			...changes
		}),
		title: 'Abschlag Dezember',
		nothingOne: () => m.mail_rule_preview_nothing_one(),
		takesOne: () => m.mail_rule_switched_on_fetch_one(),
		takesMany: (count) => m.mail_rule_switched_on_fetch({ count }),
		none: () => m.mail_rule_dry_run_none()
	},
	{
		name: 'folder',
		Page: FolderPage,
		Apply: FolderApply,
		Edit: FolderEdit,
		New: FolderNew,
		path: 'folder',
		api: 'folder-rules',
		missing: () => m.folder_rule_not_found(),
		rule: {
			...STORED,
			folder_id: 'f1',
			name: 'Strom',
			conditions: { all: [{ field: 'subfolder', op: 'matches', value: '**/post' }], not: false }
		},
		serves: { 'GET /api/v1/intake-folders': () => [folderOf()] },
		place: { id: 'f1', label: m.folder_rule_folder() },
		badge: m.folder_rules_folder({ name: 'Eingang' }),
		condition: /\*\*\/post/,
		item: (changes) => ({
			...ITEM,
			path: '/inbox/post/abschlag.pdf',
			subfolder: 'post',
			filename: 'abschlag.pdf',
			file_type: 'pdf',
			read_at: '2026-12-01T08:00:00Z',
			outcome: 'no_rule',
			...changes
		}),
		title: 'abschlag.pdf',
		nothingOne: () => m.folder_rule_preview_nothing_one(),
		takesOne: () => m.folder_rule_switched_on_scan_one(),
		takesMany: (count) => m.folder_rule_switched_on_scan({ count }),
		none: () => m.folder_rule_dry_run_none()
	}
];

function serve(channel: Channel, routes: Routes = {}) {
	const api = fakeApi({
		[`GET /api/v1/${channel.api}/r1`]: () => channel.rule,
		...channel.serves,
		'GET /api/v1/users': () => [
			{ id: 'u1', username: 'erika', display_name: 'Erika Mustermann', active: true }
		],
		'GET /api/v1/intake-spaces': () => [],
		...routes
	});
	vi.stubGlobal('fetch', api);
	return api;
}

afterEach(() => {
	session.clear();
	vi.clearAllMocks();
});

describe.each(CHANNELS)('the page of a $name rule', (channel) => {
	it('shows the rule with the channel it belongs to and its condition', async () => {
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		serve(channel);
		render(channel.Page);
		expect(await screen.findByText(channel.badge)).toBeTruthy();
		expect(screen.getByRole('heading', { name: 'Strom' })).toBeTruthy();
		expect(screen.getByText(channel.condition)).toBeTruthy();
	});

	it('says why Lekto switched the rule off', async () => {
		const reason = reasonOf('rule_disabled_deleted', { kind: 'space', name: 'Garten' });
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		serve(channel, {
			[`GET /api/v1/${channel.api}/r1`]: () => ({ ...channel.rule, disabled_reason: reason })
		});
		render(channel.Page);
		expect(
			await screen.findByText(m.rule_disabled_reason({ reason: reasonText(reason) }))
		).toBeTruthy();
	});

	it('names the space the rule files into to who manages the intake by a role alone', async () => {
		signIn('user', { id: 'u7', roles: ['manage:intake'] });
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		serve(channel, {
			[`GET /api/v1/${channel.api}/r1`]: () => ({ ...channel.rule, space_id: 's1' }),
			'GET /api/v1/intake-spaces': () => [
				intakeSpaceOf({ id: 's1', name: 'Garten', editors: ['u1'] })
			]
		});
		render(channel.Page);
		expect(await screen.findByText(/Garten/)).toBeTruthy();
	});

	it('deletes the rule and goes back to the rules of its kind', async () => {
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		const api = serve(channel, { [`DELETE /api/v1/${channel.api}/r1`]: () => noContent() });
		render(channel.Page);
		await screen.findByText(channel.badge);
		await userEvent.click(screen.getByRole('button', { name: m.rule_delete({ name: 'Strom' }) }));
		await userEvent.click(await screen.findByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith(`/ui/rules?kind=${channel.path}`));
		expect(calls(api)).toContain(`DELETE /api/v1/${channel.api}/r1`);
	});

	it('says the rule was deleted', async () => {
		const said = vi.spyOn(toast, 'success');
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		serve(channel, { [`DELETE /api/v1/${channel.api}/r1`]: () => noContent() });
		render(channel.Page);
		await screen.findByText(channel.badge);
		await userEvent.click(screen.getByRole('button', { name: m.rule_delete({ name: 'Strom' }) }));
		await userEvent.click(await screen.findByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(said).toHaveBeenCalledWith(m.rule_deleted()));
	});

	it('says that the rule is not there, without a retry', async () => {
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		serve(channel, { [`GET /api/v1/${channel.api}/r1`]: () => notFound('rule', 'r1') });
		render(channel.Page);
		expect(await screen.findByText(channel.missing())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
	});
});

describe.each(CHANNELS)('another $name rule in the address', (channel) => {
	/** The page of r1 (Strom) at `path` below it, with r2 (Wasser) beside it. */
	function shown(Page: Component, path: string, routes: Routes = {}) {
		goTo(`/ui/rules/${channel.path}/r1${path}`, { id: 'r1' });
		serve(channel, {
			[`GET /api/v1/${channel.api}/r2`]: () => ({ ...channel.rule, id: 'r2', name: 'Wasser' }),
			[`POST /api/v1/${channel.api}/dry-run`]: () => [],
			...routes
		});
		render(Page);
		return () => goTo(`/ui/rules/${channel.path}/r2${path}`, { id: 'r2' });
	}

	const theSwitch = (name: string) =>
		screen.findByRole<HTMLButtonElement>('switch', { name: m.rule_switch_on({ name }) });

	it.each([
		['page', channel.Page, ''],
		['dry run', channel.Apply, '/apply']
	])('shows nothing of the one before while it loads: its %s', async (_, Page, path) => {
		const next = shown(Page, path, { [`GET /api/v1/${channel.api}/r2`]: held().route });
		await theSwitch('Strom');
		next();
		await waitFor(() => expect(screen.queryByRole('switch')).toBeNull());
		expect(document.body.textContent).not.toContain('Strom');
	});

	it.each([
		['page', channel.Page, ''],
		['dry run', channel.Apply, '/apply']
	])('stays when the switch of the one before answers: its %s', async (_, Page, path) => {
		const late = held();
		const next = shown(Page, path, { [`PATCH /api/v1/${channel.api}/r1`]: late.route });
		await userEvent.click(await theSwitch('Strom'));
		await waitFor(() => expect(late.asked).toBe(1));

		next();
		expect((await theSwitch('Wasser')).disabled).toBe(false);
		late.answer({ ...channel.rule, enabled: true });
		await settled();
		expect(await theSwitch('Wasser')).toBeTruthy();
		expect(screen.getByRole('heading', { level: 1 }).textContent).toContain('Wasser');
	});

	it('is not asked to be deleted in place of the one before', async () => {
		const next = shown(channel.Page, '');
		await userEvent.click(
			await screen.findByRole('button', { name: m.rule_delete({ name: 'Strom' }) })
		);
		await screen.findByRole('alertdialog');
		next();
		await left('alertdialog');
	});

	it('stays once the one before is deleted, and says so', async () => {
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const late = held();
		const next = shown(channel.Page, '', { [`DELETE /api/v1/${channel.api}/r1`]: late.route });
		await userEvent.click(
			await screen.findByRole('button', { name: m.rule_delete({ name: 'Strom' }) })
		);
		await userEvent.click(await screen.findByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(late.asked).toBe(1));
		next();
		late.answer(noContent());
		await settled();
		expect(goto).not.toHaveBeenCalled();
		expect(said).toHaveBeenCalledExactlyOnceWith(m.rule_deleted());
	});

	it.each([
		['saved', () => ({ ...channel.rule }), 'success', () => m.rule_saved()],
		['refused', () => problem(409, { detail: 'taken' }), 'error', () => 'taken']
	] as [string, () => unknown, 'success' | 'error', () => string][])(
		'keeps its editor, and says that the one before was %s',
		async (_, answer, kind, text) => {
			const said = vi.spyOn(toast, kind).mockImplementation(() => '');
			const late = held();
			const next = shown(channel.Edit, '/edit', {
				[`PATCH /api/v1/${channel.api}/r1`]: late.route
			});
			await userEvent.type(await screen.findByDisplayValue('Strom'), '!');
			await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
			await waitFor(() => expect(late.asked).toBe(1));
			next();
			expect(await screen.findByDisplayValue('Wasser')).toBeTruthy();
			late.answer(answer());
			await settled();
			expect(goto).not.toHaveBeenCalled();
			expect(said).toHaveBeenCalledExactlyOnceWith(text());
		}
	);
});

describe.each(CHANNELS)('the editor of a $name rule', (channel) => {
	it.each([
		{ of: 'a stored rule, which keeps it', path: 'r1/edit', off: true },
		{ of: 'a new one, to be chosen', path: 'new', off: false }
	])('shows the channel of $of', async ({ path, off }) => {
		goTo(`/ui/rules/${channel.path}/${path}`, off ? { id: 'r1' } : {});
		serve(channel);
		render(off ? channel.Edit : channel.New);
		const field = await screen.findByLabelText<HTMLButtonElement>(channel.place.label);
		expect(selectedValue(field)).toBe(channel.place.id);
		expect(field.disabled).toBe(off);
	});
});

describe('a new mail rule', () => {
	it('files the text of a mail as the type its mailbox proposes', async () => {
		const mail = CHANNELS.find((entry) => entry.name === 'mail')!;
		goTo(`/ui/rules/${mail.path}/new`);
		serve(mail, {
			'GET /api/v1/mailboxes': () => [mailboxOf({ body_type_id: 't1' })],
			'GET /api/v1/document-types': () => [documentTypeOf({ id: 't1', name: 'E-Mail' })]
		});
		render(mail.New);
		const type = await screen.findByRole('combobox', { name: m.mail_rule_action_type() });
		expect(type.textContent).toContain('E-Mail');
	});
});

describe.each(CHANNELS)('the dry run of a $name rule', (channel) => {
	function dryRun(items: Record<string, unknown>[], routes: Routes = {}) {
		goTo(`/ui/rules/${channel.path}/r1/apply?saved=1`, { id: 'r1' });
		const api = serve(channel, {
			[`POST /api/v1/${channel.api}/dry-run`]: () => items,
			...routes
		});
		render(channel.Apply);
		return api;
	}

	it('lists what the rule would take, one row each', async () => {
		dryRun([channel.item({ id: 'i1' })]);
		expect(await screen.findByText(channel.title)).toBeTruthy();
	});

	it('says in the singular that it would not take the one item there is', async () => {
		dryRun([channel.item({ decider: 'nothing', matches: false, rule: null, rule_id: null })]);
		expect(await screen.findByText(channel.nothingOne())).toBeTruthy();
	});

	it('says that the channel has nothing yet', async () => {
		dryRun([]);
		expect(await screen.findByText(channel.none())).toBeTruthy();
	});

	it('switches the rule on and says it takes the one waiting item', async () => {
		const said = vi.spyOn(toast, 'success');
		const api = dryRun([channel.item({ id: 'i1' })], {
			[`PATCH /api/v1/${channel.api}/r1`]: () => ({ ...channel.rule, enabled: true })
		});
		await screen.findByText(channel.title);
		await userEvent.click(
			screen.getByRole('switch', { name: m.rule_switch_on({ name: 'Strom' }) })
		);
		await waitFor(() => expect(said).toHaveBeenCalledWith(channel.takesOne()));
		expect(await sentTo(api, `PATCH /api/v1/${channel.api}/r1`)).toEqual({ enabled: true });
	});

	it('says what switching on takes: only the items that wait, none, one or more', async () => {
		const said = vi.spyOn(toast, 'success');
		const taken = { decider: 'rule', rule_id: 'r1' };
		const cases: [Record<string, unknown>[], string][] = [
			[[channel.item({ id: 'i1', ...taken, waiting: false })], m.rule_switched_on()],
			[
				[
					channel.item({ id: 'i1', ...taken }),
					channel.item({ id: 'i2', ...taken, waiting: false }),
					// It waits for the rule before this one.
					channel.item({ id: 'i3', decider: 'other', rule: 'Gas', rule_id: 'r3' })
				],
				channel.takesOne()
			],
			[
				[channel.item({ id: 'i1', ...taken }), channel.item({ id: 'i2', ...taken })],
				channel.takesMany('2')
			]
		];
		for (const [items, text] of cases) {
			said.mockClear();
			const api = dryRun(items, {
				[`PATCH /api/v1/${channel.api}/r1`]: () => ({ ...channel.rule, enabled: true })
			});
			await userEvent.click(
				await screen.findByRole('switch', { name: m.rule_switch_on({ name: 'Strom' }) })
			);
			await waitFor(() => expect(said).toHaveBeenCalledWith(text));
			expect(calls(api).some((call) => call.startsWith('PATCH '))).toBe(true);
			cleanup();
		}
	});
});

describe('a mail in the dry run of a mail rule', () => {
	it('says so where it has no subject', async () => {
		const mail = CHANNELS.find((entry) => entry.name === 'mail')!;
		goTo(`/ui/rules/${mail.path}/r1/apply?saved=1`, { id: 'r1' });
		serve(mail, { [`POST /api/v1/${mail.api}/dry-run`]: () => [mail.item({ subject: '' })] });
		render(mail.Apply);
		expect(await screen.findByText(m.mail_rule_no_subject())).toBeTruthy();
	});
});

describe('a file in the dry run of a folder rule', () => {
	it('shows its subfolder with its slash, before when it was read', async () => {
		const channel = CHANNELS.find((entry) => entry.name === 'folder')!;
		goTo(`/ui/rules/${channel.path}/r1/apply?saved=1`, { id: 'r1' });
		vi.stubGlobal(
			'fetch',
			fakeApi({
				[`GET /api/v1/${channel.api}/r1`]: () => channel.rule,
				...channel.serves,
				'GET /api/v1/users': () => [],
				'GET /api/v1/intake-spaces': () => [],
				[`POST /api/v1/${channel.api}/dry-run`]: () => [channel.item({ subfolder: 'post' })]
			})
		);
		render(channel.Apply);
		expect(await screen.findByText(/^post\/ · /)).toBeTruthy();
	});
});
