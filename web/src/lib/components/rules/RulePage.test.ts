// The editor of a mail rule and of a folder rule as a page: it loads, checks and saves the way of
// every rule.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { folderOf } from '#lib/testing/system.ts';
import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
import { MAIL_RULES } from '#lib/mail-rule-channel.ts';
import ChannelRulePage from './ChannelRulePage.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

interface Channel {
	name: string;
	/** The description of the channel the page is given. */
	rules: typeof MAIL_RULES | typeof FOLDER_RULES;
	/** The path of the rules of the channel in the UI and in the API. */
	path: string;
	api: string;
	rule: Record<string, unknown>;
	/** What the API serves besides the rule, the users and the spaces. */
	serves: Record<string, () => unknown>;
	/** A text the page shows once the rule is loaded. */
	loaded: () => Promise<unknown>;
	/** What the API refuses at the first condition, and the words the page shows for it. */
	refusal: { detail: string; shown: string };
}

const STORED = {
	priority: 1,
	user_id: 'u1',
	space_id: null,
	enabled: true,
	disabled_reason: null,
	created_at: '2026-11-04T10:00:00Z',
	updated_at: '2026-11-04T10:00:00Z'
};

const CHANNELS: Channel[] = [
	{
		name: 'mail',
		rules: MAIL_RULES,
		path: 'mail',
		api: 'mail-rules',
		rule: {
			...STORED,
			id: 'r1',
			mailbox_id: 'm1',
			name: 'Strom',
			conditions: { all: [{ field: 'sender', op: 'ends_with', value: '@stadtwerke.example' }] },
			parts: 'all',
			text_type_id: null,
			after: []
		},
		serves: {
			'GET /api/v1/mailboxes': () => [
				{ id: 'm1', name: 'Household', folders: ['INBOX'], status: { keywords: [] } }
			],
			'GET /api/v1/document-types': () => []
		},
		loaded: () => screen.findByDisplayValue('@stadtwerke.example'),
		refusal: {
			detail: "conditions.all[0]: operator 'ends_with' does not apply to folder",
			shown: "operator 'ends_with' does not apply to folder"
		}
	},
	{
		name: 'folder',
		rules: FOLDER_RULES,
		path: 'folder',
		api: 'folder-rules',
		rule: {
			...STORED,
			id: 'r1',
			folder_id: 'f1',
			name: 'Post',
			conditions: { all: [{ field: 'subfolder', op: 'matches', value: '**/post' }] }
		},
		serves: { 'GET /api/v1/intake-folders': () => [folderOf()] },
		loaded: () => screen.findByDisplayValue('**/post'),
		refusal: {
			detail: 'conditions.all[0]: not a valid pattern',
			shown: 'not a valid pattern'
		}
	}
];

function serve(channel: Channel, patch: () => unknown) {
	const api = fakeApi({
		[`GET /api/v1/${channel.api}/r1`]: () => channel.rule,
		...channel.serves,
		'GET /api/v1/users': () => [
			{ id: 'u1', username: 'erika', display_name: 'Erika Mustermann', active: true }
		],
		'GET /api/v1/spaces': () => [],
		[`PATCH /api/v1/${channel.api}/r1`]: patch
	});
	vi.stubGlobal('fetch', api);
	return api;
}

afterEach(() => {
	vi.clearAllMocks();
});

describe.each(CHANNELS)('the editor of a $name rule, as a page', (channel) => {
	it('shows what the API refuses at the condition it names', async () => {
		goTo(`/ui/rules/${channel.path}/r1/edit`, { id: 'r1' });
		serve(channel, () => problem(422, { detail: channel.refusal.detail }));
		render(ChannelRulePage, { channel: channel.rules as never, id: 'r1' });
		await channel.loaded();
		await userEvent.click(await screen.findByRole('button', { name: m.rule_save() }));

		const value = await screen.findByLabelText(m.rule_condition_value());
		await waitFor(() => expect(value.getAttribute('aria-invalid')).toBe('true'));
		expect(screen.getByText(channel.refusal.shown)).toBeTruthy();
		// Above the buttons only that something is wrong, not the API's place.
		expect(screen.getByText(m.rule_form_invalid())).toBeTruthy();
		expect(screen.queryByText(/conditions\.all/)).toBeNull();
		expect(goto).not.toHaveBeenCalled();
	});

	it('saves switched off and goes on to the dry run', async () => {
		goTo(`/ui/rules/${channel.path}/r1/edit`, { id: 'r1' });
		const api = serve(channel, () => channel.rule);
		render(ChannelRulePage, { channel: channel.rules as never, id: 'r1' });
		await channel.loaded();
		await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith(`/ui/rules/${channel.path}/r1/apply?saved=1`)
		);
		const sent = api.mock.calls.find(([request]) => request.method === 'PATCH')![0];
		expect((await sent.json()).enabled).toBe(false);
		expect(calls(api)).toContain(`PATCH /api/v1/${channel.api}/r1`);
	});
});
