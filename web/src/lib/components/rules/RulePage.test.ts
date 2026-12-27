// The pages of a mail rule and of a folder rule: the editor loads, checks and saves the way of
// every rule; the rule's page and its dry run switch it on and off.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, notFound, problem, sentTo } from '#lib/testing/api.ts';
import { follow, HERE, leave } from '#lib/testing/leaving.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { selectedValue } from '#lib/testing/select.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
import { MAIL_RULES } from '#lib/mail-rule-channel.ts';
import ChannelRuleApply from './ChannelRuleApply.svelte';
import ChannelRuleDetail from './ChannelRuleDetail.svelte';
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
	/** The label of the field that chooses the mailbox or the folder, and what a new rule can
	 * be added to. */
	place: { label: () => string; query: string; choices: Record<string, unknown>[] };
	/** What the API says when the rule is not there. */
	missing: () => string;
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
			conditions: {
				all: [{ field: 'sender', op: 'ends_with', value: '@stadtwerke.example' }],
				not: false
			},
			parts: 'all',
			text_type_id: null,
			after: []
		},
		serves: {
			'GET /api/v1/mailboxes': () => [mailboxOf({ id: 'm1', name: 'Household' })],
			'GET /api/v1/document-types': () => []
		},
		loaded: () => screen.findByDisplayValue('@stadtwerke.example'),
		refusal: {
			detail: "conditions.all[0]: operator 'ends_with' does not apply to folder",
			shown: "operator 'ends_with' does not apply to folder"
		},
		place: {
			label: () => m.mail_rule_mailbox(),
			query: 'mailbox',
			choices: [mailboxOf({ id: 'm1', name: 'Household' }), mailboxOf({ id: 'm2', name: 'Office' })]
		},
		missing: () => m.mail_rule_not_found()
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
			conditions: { all: [{ field: 'subfolder', op: 'matches', value: '**/post' }], not: false }
		},
		serves: { 'GET /api/v1/intake-folders': () => [folderOf()] },
		loaded: () => screen.findByDisplayValue('**/post'),
		refusal: {
			detail: 'conditions.all[0]: not a valid pattern',
			shown: 'not a valid pattern'
		},
		place: {
			label: () => m.folder_rule_folder(),
			query: 'folder',
			choices: [folderOf({ id: 'f1', name: 'Eingang' }), folderOf({ id: 'f2', name: 'Scanner' })]
		},
		missing: () => m.folder_rule_not_found()
	}
];

function serve(channel: Channel, patch: () => unknown, routes: Record<string, () => unknown> = {}) {
	const api = fakeApi({
		[`GET /api/v1/${channel.api}/r1`]: () => channel.rule,
		...channel.serves,
		'GET /api/v1/users': () => [
			{ id: 'u1', username: 'erika', display_name: 'Erika Mustermann', active: true }
		],
		'GET /api/v1/intake-spaces': () => [],
		[`PATCH /api/v1/${channel.api}/r1`]: patch,
		...routes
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
		await userEvent.type(screen.getByDisplayValue(channel.rule.name as string), '!');
		await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
		const dryRun = `/ui/rules/${channel.path}/r1/apply?saved=1`;
		await waitFor(() => expect(goto).toHaveBeenCalledWith(dryRun));
		// Saved: nobody is asked about changes on the way there.
		expect(leave(new URL(dryRun, HERE), { type: 'goto' })).toBe(false);
		expect((await sentTo(api, `PATCH /api/v1/${channel.api}/r1`)).enabled).toBe(false);
	});

	it('starts a new rule at the place the address names, else at the first one', async () => {
		const places = {
			[`GET /api/v1/${channel.path === 'mail' ? 'mailboxes' : 'intake-folders'}`]: () =>
				channel.place.choices
		};
		for (const [address, shown] of [
			[`?${channel.place.query}=${channel.place.choices[1].id}`, channel.place.choices[1].id],
			['', channel.place.choices[0].id]
		] as const) {
			goTo(`/ui/rules/${channel.path}/new${address}`);
			serve(channel, () => channel.rule, places);
			const view = render(ChannelRulePage, { channel: channel.rules as never, id: null });
			const field = await screen.findByLabelText(channel.place.label());
			expect(selectedValue(field)).toBe(shown);
			view.unmount();
		}
	});

	it('is cancelled without a question, though other ways out of the changes ask', async () => {
		goTo(`/ui/rules/${channel.path}/r1/edit`, { id: 'r1' });
		serve(channel, () => channel.rule);
		render(ChannelRulePage, { channel: channel.rules as never, id: 'r1' });
		await channel.loaded();
		await userEvent.type(screen.getByDisplayValue(channel.rule.name as string), '!');

		expect(follow(screen.getByRole('link', { name: m.cancel() }))).toBe(false);
		expect(follow(screen.getByRole('link', { name: channel.rule.name as string }))).toBe(true);
	});

	it('goes back to the list, not to the rule, when the rule is not there', async () => {
		goTo(`/ui/rules/${channel.path}/r1/edit`, { id: 'r1' });
		serve(channel, () => channel.rule, {
			[`GET /api/v1/${channel.api}/r1`]: () => notFound('rule', 'r1')
		});
		render(ChannelRulePage, { channel: channel.rules as never, id: 'r1' });
		await screen.findByText(channel.missing());
		const back = screen.getByRole('link', { name: m.nav_rules() });
		expect(back.getAttribute('href')).toBe(`/ui/rules?kind=${channel.path}`);
	});
});

describe.each(CHANNELS)('the switch of a $name rule', (channel) => {
	it.each([
		['page', ChannelRuleDetail],
		['dry run', ChannelRuleApply]
	])('shows the rule as it was switched: on its %s', async (_, Page) => {
		goTo(`/ui/rules/${channel.path}/r1`, { id: 'r1' });
		const api = serve(channel, () => ({ ...channel.rule, enabled: false }), {
			[`POST /api/v1/${channel.api}/dry-run`]: () => []
		});
		render(Page, { channel: channel.rules as never, id: 'r1' });
		const name = channel.rule.name as string;
		await userEvent.click(await screen.findByRole('switch', { name: m.rule_switch_off({ name }) }));
		expect(await screen.findByRole('switch', { name: m.rule_switch_on({ name }) })).toBeTruthy();
		expect(await sentTo(api, `PATCH /api/v1/${channel.api}/r1`)).toEqual({ enabled: false });
	});
});
