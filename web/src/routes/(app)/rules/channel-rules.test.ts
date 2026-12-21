// The page of a mail rule and of a folder rule and their dry run, once for both channels.
import { cleanup, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import type { Component } from 'svelte';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, noContent, notFound, type Routes } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import FolderApply from './folder/[id]/apply/+page.svelte';
import FolderPage from './folder/[id]/+page.svelte';
import MailApply from './mail/[id]/apply/+page.svelte';
import MailPage from './mail/[id]/+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

interface Channel {
	name: string;
	Page: Component;
	Apply: Component;
	/** The path of the rules of the channel in the UI and in the API. */
	path: string;
	api: string;
	/** What it says when the rule is not there. */
	missing: () => string;
	rule: Record<string, unknown>;
	/** What the API serves besides the rule, the users and the spaces. */
	serves: Routes;
	/** The badge of the channel the rule belongs to. */
	badge: string;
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
		path: 'mail',
		api: 'mail-rules',
		missing: () => m.mail_rule_not_found(),
		rule: {
			...STORED,
			mailbox_id: 'm1',
			name: 'Strom',
			conditions: { all: [{ field: 'sender', op: 'ends_with', value: '@stadtwerke.example' }] },
			parts: 'all',
			text_type_id: null,
			after: []
		},
		serves: {
			'GET /api/v1/mailboxes': () => [mailboxOf()],
			'GET /api/v1/document-types': () => []
		},
		badge: m.mail_rules_mailbox({ name: 'Haushalt' }),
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
		path: 'folder',
		api: 'folder-rules',
		missing: () => m.folder_rule_not_found(),
		rule: {
			...STORED,
			folder_id: 'f1',
			name: 'Strom',
			conditions: { all: [{ field: 'subfolder', op: 'matches', value: '**/post' }] }
		},
		serves: { 'GET /api/v1/intake-folders': () => [folderOf()] },
		badge: m.folder_rules_folder({ name: 'Eingang' }),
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
		'GET /api/v1/spaces': () => [],
		...routes
	});
	vi.stubGlobal('fetch', api);
	return api;
}

afterEach(() => {
	vi.clearAllMocks();
	vi.restoreAllMocks();
});

describe.each(CHANNELS)('the page of a $name rule', (channel) => {
	it('shows the rule with the channel it belongs to', async () => {
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		serve(channel);
		render(channel.Page);
		expect(await screen.findByText(channel.badge)).toBeTruthy();
		expect(screen.getByRole('heading', { name: 'Strom' })).toBeTruthy();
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
		const sent = api.mock.calls.find(([request]) => request.method === 'PATCH')![0];
		expect(await sent.json()).toEqual({ enabled: true });
	});

	it('says what switching on takes: only the items that wait, none, one or more', async () => {
		const said = vi.spyOn(toast, 'success');
		const taken = { decider: 'rule', rule_id: 'r1' };
		const cases: [Record<string, unknown>[], string][] = [
			[[channel.item({ id: 'i1', ...taken, waiting: false })], m.rule_switched_on()],
			[
				[
					channel.item({ id: 'i1', ...taken }),
					channel.item({ id: 'i2', ...taken, waiting: false })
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
			expect(api.mock.calls.some(([request]) => request.method === 'PATCH')).toBe(true);
			cleanup();
		}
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
				'GET /api/v1/spaces': () => [],
				[`POST /api/v1/${channel.api}/dry-run`]: () => [channel.item({ subfolder: 'post' })]
			})
		);
		render(channel.Apply);
		expect(await screen.findByText(/^post\/ · /)).toBeTruthy();
	});
});
