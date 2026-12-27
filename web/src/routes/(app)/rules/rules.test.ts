// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { dateFromApi } from '#lib/rules/model.ts';
import { describeDate } from '#lib/rules/describe.ts';
import { reasonText } from '#lib/reasons.ts';
import { session } from '#lib/session.svelte.ts';
import {
	calls,
	fakeApi,
	held,
	inTurn,
	masterData,
	problem,
	type Routes
} from '#lib/testing/api.ts';
import { fieldOf, lookupOf, spaceOf } from '#lib/testing/master-data.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { mailRuleOf, ruleOf } from '#lib/testing/rules.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import type { Right } from '#lib/token-rights.ts';
import Page from './+page.svelte';
import { goto } from '$app/navigation';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

type Rule = components['schemas']['RuleOut'];

const DUE = fieldOf({ id: 'due', name: 'Kündbar bis', key: 'kuendbar_bis', data_type: 'date' });

function start(rules: Rule[], routes: Routes = {}) {
	vi.stubGlobal(
		'fetch',
		fakeApi({
			'GET /api/v1/rules': () => rules,
			'GET /api/v1/users': () => [],
			'GET /api/v1/spaces': () => [],
			'GET /api/v1/fields': () => [DUE],
			...routes
		})
	);
	render(Page);
}

beforeEach(() => signIn('user', { id: 'u1', username: 'john' }));
afterEach(() => session.clear());

describe('the rules', () => {
	it('names in the list the date a rule by date runs on, not only its trigger', async () => {
		const date = {
			base: 'field' as const,
			field_id: 'due',
			shift: { count: -14, unit: 'days' as const },
			bound: null,
			end_of: null
		};
		start([
			ruleOf({ id: 'r1', name: 'Kündigen', triggers: ['date'], date }),
			ruleOf({ id: 'r2', name: 'Eingang', triggers: ['ingest'] })
		]);
		const row = (await screen.findByText('Kündigen')).closest('li')!;
		await waitFor(() =>
			expect(row.textContent).toContain(
				describeDate(dateFromApi(date), lookupOf({ fields: [DUE] }))
			)
		);
		expect(row.textContent).not.toContain(m.rule_trigger_date());
		expect(screen.getByText('Eingang').closest('li')?.textContent).toContain(
			m.rule_trigger_ingest()
		);
	});

	it('are switched and edited in the list by who may change them, the others see their state', async () => {
		start(
			[
				ruleOf({ id: 'r1', name: 'Haushalt', scope: 'space', space_id: 'home' }),
				ruleOf({ id: 'r2', name: 'Lesend', scope: 'space', space_id: 'read' }),
				ruleOf({ id: 'r3', name: 'Global', enabled: false })
			],
			{
				'GET /api/v1/spaces': () => [
					spaceOf({ id: 'home', name: 'Haushalt' }),
					spaceOf({ id: 'read', name: 'Lesen', role: 'read' })
				]
			}
		);
		const row = async (name: string) =>
			within((await screen.findByRole('link', { name: m.rule_open({ name }) })).closest('li')!);
		const own = await row('Haushalt');
		expect(await own.findByRole('switch')).toBeTruthy();
		expect(own.getByRole('link', { name: m.rule_edit_title({ name: 'Haushalt' }) })).toBeTruthy();
		for (const [name, state] of [
			['Lesend', m.rule_on()],
			['Global', m.rule_off()]
		]) {
			const theirs = await row(name);
			expect(theirs.getByText(state)).toBeTruthy();
			expect(theirs.queryByRole('switch')).toBeNull();
			expect(theirs.queryByRole('link', { name: m.rule_edit_title({ name }) })).toBeNull();
		}
	});

	it('show those switched off too, with the reason of one Lekto switched off', async () => {
		const reason = reasonOf('rule_disabled_choice', { field: 'Betrag' });
		const off = ruleOf({ id: 'r1', name: 'Alt', enabled: false, disabled_reason: reason });
		start([off], {
			'GET /api/v1/rules': (_, url) =>
				url.searchParams.get('include_disabled') === 'true' ? [off] : []
		});
		const why = m.rule_disabled_reason({ reason: reasonText(reason) });
		expect(await screen.findByText(why)).toBeTruthy();
	});

	it('show a switch as the server has it once it was flipped', async () => {
		signIn('admin', { id: 'u1' });
		const rule = ruleOf({ id: 'r1', name: 'Eingang' });
		start([rule], {
			...masterData(),
			'GET /api/v1/rules': () => [rule],
			'GET /api/v1/mail-rules': () => [],
			'GET /api/v1/folder-rules': () => [],
			'PATCH /api/v1/rules/r1': () => ({ ...rule, enabled: false })
		});
		await userEvent.click(await screen.findByRole('switch'));
		await settled();
		expect(screen.getByRole('switch').getAttribute('aria-checked')).toBe('false');
	});

	it('are asked for those of all users while an admin includes them, and only then', async () => {
		signIn('admin', { id: 'admin-1' });
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/rules': () => [ruleOf()],
			'GET /api/v1/mail-rules': () => [],
			'GET /api/v1/folder-rules': () => []
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await followsReach(api);
	});

	it('stay in sight below the problem when they cannot be read anew', async () => {
		const read = inTurn(
			() => [ruleOf({ name: 'Eingang' })],
			() => problem(500, { detail: 'boom' }),
			() => [ruleOf({ name: 'Ausgang' })]
		);
		start([], { 'GET /api/v1/rules': read });
		await screen.findByText('Eingang');
		masterDataDialogs.saved();
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(screen.getByText('Eingang')).toBeTruthy();

		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByText('Ausgang')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});
});

describe('the rules of the intake channels', () => {
	const MAIL = mailRuleOf({ id: 'm1', mailbox_id: 'mb1' });

	function serve(routes: Routes = {}): ReturnType<typeof fakeApi> {
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/rules': () => [ruleOf({ id: 'r1', name: 'Eingang' })],
			'GET /api/v1/mail-rules': () => [MAIL],
			'GET /api/v1/folder-rules': () => [],
			...routes
		});
		vi.stubGlobal('fetch', api);
		return api;
	}

	const kinds = () => screen.queryByRole('group', { name: m.rules_kind() });

	it('are chosen beside the rules of the documents by who may manage the intake', async () => {
		goTo('/ui/rules?kind=mail');
		signIn('user', { roles: ['manage:intake'] });
		const api = serve();
		render(Page);
		const choice = await screen.findByRole('group', { name: m.rules_kind() });
		expect(within(choice).getAllByRole('button')).toHaveLength(3);
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/mail-rules'));
		// The Mails are chosen: the rules of the documents stand aside.
		expect(screen.queryByText('Eingang')).toBeNull();
	});

	it('lead to the list of another kind, and to a new rule of the kind shown', async () => {
		goTo('/ui/rules?kind=mail');
		signIn('user', { roles: ['manage:intake'] });
		serve();
		render(Page);
		const choice = await screen.findByRole('group', { name: m.rules_kind() });
		const [add] = await screen.findAllByRole('link', { name: m.rules_new() });
		expect(add.getAttribute('href')).toBe('/ui/rules/mail/new');
		await userEvent.click(
			within(choice).getByRole('button', { name: new RegExp(m.rules_kind_folder()) })
		);
		expect(goto).toHaveBeenLastCalledWith('/ui/rules?kind=folder', { reset: false });
	});

	it.each([
		['no role', []],
		['the neighbours of the intake', ['manage:system', 'manage:document_types']]
	] as [string, Right[]][])('are not offered to who has %s', async (_, roles) => {
		goTo('/ui/rules?kind=mail');
		signIn('user', { roles });
		const api = serve();
		render(Page);
		// The kind the URL names is left for the rules of the documents.
		expect(await screen.findByText('Eingang')).toBeTruthy();
		expect(kinds()).toBeNull();
		expect(calls(api).filter((call) => /mail-rules|folder-rules|mailboxes/.test(call))).toEqual([]);
	});

	describe('that cannot be read', () => {
		const boom = () => problem(500, { detail: 'boom' });
		beforeEach(() => signIn('user', { roles: ['manage:intake'] }));

		it.each([
			['mail', m.mail_rules_mailbox({ name: 'Haushalt' })],
			['folder', m.folder_rules_folder({ name: 'Eingang' })]
		])(
			'say so in the tab of %s, whatever else answers after, and are asked again',
			async (kind, section) => {
				goTo(`/ui/rules?kind=${kind}`);
				const late = held();
				const api = serve({
					'GET /api/v1/rules': late.route,
					'GET /api/v1/mailboxes': () => [mailboxOf()],
					'GET /api/v1/intake-folders': () => [folderOf()],
					[`GET /api/v1/${kind}-rules`]: inTurn(boom, () => [])
				});
				render(Page);
				expect((await screen.findByRole('alert')).textContent).toContain('boom');
				late.answer([]);
				await settled(api);
				expect(screen.getByRole('alert').textContent).toContain('boom');

				await userEvent.click(screen.getByRole('button', { name: m.retry() }));
				expect(await screen.findByText(section)).toBeTruthy();
				expect(screen.queryByRole('alert')).toBeNull();
			}
		);

		it('leave the rules of the other kind in sight', async () => {
			goTo('/ui/rules?kind=mail');
			const api = serve({
				'GET /api/v1/mailboxes': () => [mailboxOf()],
				'GET /api/v1/mail-rules': () => [],
				'GET /api/v1/folder-rules': boom
			});
			render(Page);
			const section = m.mail_rules_mailbox({ name: 'Haushalt' });
			expect(await screen.findByText(section)).toBeTruthy();
			await settled(api);
			expect(screen.queryByRole('alert')).toBeNull();
		});

		it('leave the rules of the documents in sight', async () => {
			goTo('/ui/rules');
			const late = held();
			const api = serve({ 'GET /api/v1/folder-rules': late.route });
			render(Page);
			expect(await screen.findByText('Eingang')).toBeTruthy();
			late.answer(boom());
			await settled(api);
			expect(screen.getByText('Eingang')).toBeTruthy();
			expect(screen.queryByRole('alert')).toBeNull();
		});

		it('are asked again with the rules of the documents, for their count', async () => {
			goTo('/ui/rules');
			serve({
				'GET /api/v1/rules': inTurn(boom, () => []),
				'GET /api/v1/mail-rules': inTurn(boom, () => [MAIL])
			});
			render(Page);
			await userEvent.click(await screen.findByRole('button', { name: m.retry() }));
			const mails = screen.getByRole('button', { name: new RegExp(`^${m.rules_kind_mail()}`) });
			await waitFor(() => expect(mails.textContent).toMatch(/1\s*$/));
		});
	});
});
