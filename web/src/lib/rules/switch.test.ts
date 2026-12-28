import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeApi, problem } from '#lib/testing/api.ts';

const { success, reportError } = vi.hoisted(() => ({ success: vi.fn(), reportError: vi.fn() }));
vi.mock('svelte-sonner', () => ({ toast: { success } }));
vi.mock('#lib/errors.ts', () => ({ reportError }));

import { m } from '#lib/paraglide/messages.js';
import { folderRuleOf, mailRuleOf, ruleOf } from '#lib/testing/rules.ts';
import { folderOf, mailboxOf, webhookOf } from '#lib/testing/system.ts';
import {
	switchFolder,
	switchFolderRule,
	switchMailbox,
	switchMailRule,
	switchRule,
	switchWebhook
} from './switch.ts';

afterEach(() => {
	vi.clearAllMocks();
});

const RULE = ruleOf({ enabled: false });

function stub(status = 200) {
	const answer = (body: unknown) => () => (status === 200 ? body : problem(status));
	const fetch = fakeApi({
		'PATCH /api/v1/rules/r1': answer(RULE),
		'PATCH /api/v1/mail-rules/m1': answer(mailRuleOf({ id: 'm1' })),
		'PATCH /api/v1/folder-rules/o1': answer(folderRuleOf({ id: 'o1' })),
		'PATCH /api/v1/mailboxes/b1': answer(mailboxOf({ id: 'b1' })),
		'PATCH /api/v1/intake-folders/f1': answer(folderOf({ id: 'f1' })),
		'PATCH /api/v1/webhooks/w1': answer(webhookOf({ id: 'w1' }))
	});
	vi.stubGlobal('fetch', fetch);
	return fetch;
}

const RULES = [m.rule_switched_on, m.rule_switched_off] as const;
const KINDS = [
	['rules/r1', switchRule, 'enabled', RULES],
	['mail-rules/m1', switchMailRule, 'enabled', RULES],
	['folder-rules/o1', switchFolderRule, 'enabled', RULES],
	['mailboxes/b1', switchMailbox, 'enabled', [m.mailbox_switched_on, m.mailbox_switched_off]],
	['intake-folders/f1', switchFolder, 'enabled', [m.folder_switched_on, m.folder_switched_off]],
	['webhooks/w1', switchWebhook, 'active', [m.webhook_switched_on, m.webhook_switched_off]]
] as const;

describe('switching a rule, a channel or a webhook', () => {
	it.each(KINDS)('changes %s at its own path and says so', async (path, change, key, [on, off]) => {
		const id = path.split('/')[1];
		const sent = [true, false].map((value) => [`PATCH /api/v1/${path}`, { [key]: value }]);
		const fetch = stub();
		expect(await change(id, true)).toMatchObject({ id });
		expect(success).toHaveBeenLastCalledWith(on());
		await change(id, false);
		expect(success).toHaveBeenLastCalledWith(off());
		const asked = fetch.mock.calls.map(async ([request]) => [
			`${request.method} ${new URL(request.url).pathname}`,
			await request.json()
		]);
		expect(await Promise.all(asked)).toEqual(sent);
	});

	it('says what the caller gives in place of the usual words', async () => {
		stub();
		await switchMailRule('m1', true, 'Takes 3 mails.');
		expect(success).toHaveBeenLastCalledWith('Takes 3 mails.');
	});

	it('reports a failure as every error and hands back nothing', async () => {
		stub(409);
		expect(await switchRule('r1', true)).toBeNull();
		expect(reportError).toHaveBeenCalledOnce();
		expect(success).not.toHaveBeenCalled();
	});
});
