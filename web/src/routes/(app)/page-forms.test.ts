// The forms that are a page of their own, and "Abbrechen" in them, a link to where one came from:
// it drops what was typed, unasked. Opened elsewhere it drops nothing, nor does another link to
// the same address (the one above the title, the menu).
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { tick, type Component } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, masterData, ruleDates, type Routes } from '#lib/testing/api.ts';
import { follow } from '#lib/testing/leaving.ts';
import { userOf } from '#lib/testing/master-data.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { folderRuleOf, mailRuleOf, ruleOf } from '#lib/testing/rules.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf, webhookOf } from '#lib/testing/system.ts';
import RuleEdit from './rules/[id]/edit/+page.svelte';
import RuleNew from './rules/new/+page.svelte';
import FolderEdit from './rules/folder/[id]/edit/+page.svelte';
import FolderNew from './rules/folder/new/+page.svelte';
import MailEdit from './rules/mail/[id]/edit/+page.svelte';
import MailNew from './rules/mail/new/+page.svelte';
import WebhookEdit from './webhooks/[id]/edit/+page.svelte';
import WebhookNew from './webhooks/new/+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/leaving.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const RULE = { name: 'Strom', enabled: false };
const USER = userOf({ id: 'u1', username: 'erika', display_name: 'Erika Mustermann' });

const ROUTES: Routes = {
	...masterData({ users: [USER], mailboxes: [mailboxOf()], 'intake-folders': [folderOf()] }),
	...ruleDates(),
	'GET /api/v1/rules/r1': () => ruleOf(RULE),
	'GET /api/v1/mail-rules/r1': () =>
		mailRuleOf({ ...RULE, user_id: 'u1', conditions: { all: [], not: false }, parts: 'all' }),
	'GET /api/v1/folder-rules/r1': () =>
		folderRuleOf({ ...RULE, user_id: 'u1', conditions: { all: [], not: false } }),
	'GET /api/v1/webhooks/hook': () => webhookOf({ name: 'Strom' })
};

const PAGES: [string, Component, string, string?][] = [
	['a new rule', RuleNew, '/ui/rules/new'],
	['a rule', RuleEdit, '/ui/rules/r1/edit', 'r1'],
	['a new mail rule', MailNew, '/ui/rules/mail/new'],
	['a mail rule', MailEdit, '/ui/rules/mail/r1/edit', 'r1'],
	['a new folder rule', FolderNew, '/ui/rules/folder/new'],
	['a folder rule', FolderEdit, '/ui/rules/folder/r1/edit', 'r1'],
	['a new webhook', WebhookNew, '/ui/webhooks/new'],
	['a webhook', WebhookEdit, '/ui/webhooks/hook/edit', 'hook']
];

beforeEach(() => {
	signIn('admin', { id: 'u1', username: 'erika' });
	vi.stubGlobal('fetch', fakeApi(ROUTES));
});
afterEach(() => session.clear());

describe.each(PAGES)('the form of %s', (_, Page, address, id) => {
	/** The page, with something typed into it. */
	async function typed() {
		goTo(address, id ? { id } : {});
		render(Page);
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'x');
		const cancel = screen.getByRole('link', { name: m.cancel() });
		// The link above the title.
		const back = screen.getAllByRole('link').find((link) => link !== cancel)!;
		return { cancel, back };
	}

	it('is left by "Abbrechen" without a question', async () => {
		const { cancel } = await typed();
		expect(follow(cancel)).toBe(false);
	});

	it('asks at another link to the same address, also once "Abbrechen" was opened elsewhere', async () => {
		const { cancel, back } = await typed();
		expect(back.getAttribute('href')).toBe(cancel.getAttribute('href'));
		follow(cancel, { ctrlKey: true });
		await tick();
		expect(follow(back)).toBe(true);
	});
});
