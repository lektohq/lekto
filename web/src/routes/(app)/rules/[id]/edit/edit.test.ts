// The page that edits a rule: its editor only for who may change the rule.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { ruleHref, savedRuleHref } from '#lib/addresses.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, masterData, problem, sentTo } from '#lib/testing/api.ts';
import { spaceOf, tagOf } from '#lib/testing/master-data.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { cond, ruleOf } from '#lib/testing/rules.ts';
import { choose, selectedValue } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { previewRoutes } from '#lib/testing/templates.ts';
import { settled } from '#lib/testing/time.ts';
import type { Right } from '#lib/token-rights.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const rule = (changes: Parameters<typeof ruleOf>[0] = {}) =>
	ruleOf({ name: 'Muster Versicherung', ...changes });

const serve = (found: ReturnType<typeof rule>) =>
	vi.stubGlobal('fetch', fakeApi({ ...masterData(), 'GET /api/v1/rules/r1': () => found }));

beforeEach(() => goTo('/ui/rules/r1/edit', { id: 'r1' }));
afterEach(() => {
	session.clear();
	vi.clearAllMocks();
});

describe('the page that edits a rule', () => {
	it('gives an admin the editor', async () => {
		signIn('admin');
		serve(rule());
		render(Page);
		expect(await screen.findByDisplayValue('Muster Versicherung')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('goes back to the rule after saving, which says that it was saved switched off', async () => {
		signIn('admin');
		const found = rule({
			conditions: { all: [cond('contact', 'present')], not: false },
			actions: [{ type: 'add_tags', tag_ids: ['t1'] }]
		});
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData({ tags: [tagOf({ id: 't1', name: 'Steuer' })] }),
				'GET /api/v1/rules/r1': () => found,
				'PUT /api/v1/rules/r1': () => ({ ...found, enabled: false })
			})
		);
		render(Page);
		await userEvent.type(await screen.findByDisplayValue('Muster Versicherung'), ' neu');
		await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
		await waitFor(() => expect(goto).toHaveBeenCalledExactlyOnceWith(savedRuleHref(found.id)));
	});

	it('moves the rule where it was put, and changes nothing where nothing changed', async () => {
		signIn('admin');
		const found = rule({
			conditions: { all: [cond('contact', 'present')], not: false },
			actions: [{ type: 'force_review' as const, reason: 'Vertrag' }]
		});
		const api = fakeApi({
			...masterData({ spaces: [spaceOf({ id: 's1', name: 'Haushalt' })] }),
			...previewRoutes(),
			'GET /api/v1/rules/r1': () => found,
			'PUT /api/v1/rules/r1': () => found
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByDisplayValue('Muster Versicherung');
		const save = () => userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
		await save();
		await waitFor(() => expect(goto).toHaveBeenCalledExactlyOnceWith(ruleHref(found.id)));
		expect(calls(api)).not.toContain('PUT /api/v1/rules/r1');
		await choose(userEvent, screen.getByLabelText(m.rule_scope()), 's1');
		await save();
		expect(await sentTo(api, 'PUT /api/v1/rules/r1')).toMatchObject({
			scope: 'space',
			space_id: 's1'
		});
	});

	it('says why instead of the editor to who may not change a global rule', async () => {
		signIn('user');
		serve(rule());
		render(Page);
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain(m.error_forbidden());
		expect(alert.textContent).toContain(
			m.reason_admins_only({ action: m.action_change_global_rules() })
		);
		expect(screen.queryByDisplayValue('Muster Versicherung')).toBeNull();
		// No "Try again"; the way back is the rule.
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		expect(screen.getByRole('link', { name: /Muster Versicherung/ }).getAttribute('href')).toBe(
			'/ui/rules/r1'
		);
	});

	it('sends even an admin to the type for the rule of a title pattern', async () => {
		signIn('admin');
		serve(rule({ managed_by_document_type_id: 't1' }));
		render(Page);
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain(
			m.reason_rule_follows_type({ type: 'Muster Versicherung' })
		);
		expect(screen.queryByDisplayValue('Muster Versicherung')).toBeNull();
		expect(
			screen.getByRole('button', { name: m.rule_title_pattern_of({ type: 'Muster Versicherung' }) })
		).toBeTruthy();
	});

	it.each([
		['who maintains the document types', ['manage:document_types'], true],
		['who may only create them', ['manage:document_types_create'], false],
		['who maintains contacts', ['manage:contacts'], false],
		['who holds no role', [], false]
	] as [string, Right[], boolean][])(
		'offers the way to the type, for a title pattern, to %s',
		async (_, roles, offered) => {
			signIn('user', { roles });
			serve(rule({ managed_by_document_type_id: 't1' }));
			render(Page);
			const alert = await screen.findByRole('alert');
			expect(alert.textContent).toContain(
				m.reason_rule_follows_type({ type: 'Muster Versicherung' })
			);
			expect(
				screen.queryByRole('button', {
					name: m.rule_title_pattern_of({ type: 'Muster Versicherung' })
				}) !== null
			).toBe(offered);
		}
	);

	it('holds nothing of the rule before once the address names another', async () => {
		signIn('admin');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData({ spaces: [spaceOf({ id: 's1', name: 'Haushalt' })] }),
				'GET /api/v1/rules/r1': () => rule(),
				'GET /api/v1/rules/r2': () => rule({ id: 'r2', name: 'Muster Stadtwerke' })
			})
		);
		render(Page);
		const place = () => screen.getByLabelText(m.rule_scope());
		// Moved, and refused for want of a name.
		await userEvent.clear(await screen.findByDisplayValue('Muster Versicherung'));
		await choose(userEvent, place(), 's1');
		await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
		expect(screen.getByText(m.rule_form_invalid())).toBeTruthy();

		goTo('/ui/rules/r2/edit', { id: 'r2' });
		expect(await screen.findByDisplayValue('Muster Stadtwerke')).toBeTruthy();
		expect(selectedValue(place())).toBe('global');
		expect(screen.queryByText(m.rule_form_invalid())).toBeNull();
	});

	it.each([
		['saved', () => rule({ version: 2 }), 'success', () => m.rule_saved()],
		['refused', () => problem(409, { detail: 'taken' }), 'error', () => 'taken']
	] as [string, () => unknown, 'success' | 'error', () => string][])(
		'leaves who went on to another rule there, and says that the one before was %s',
		async (_, answer, kind, text) => {
			signIn('admin');
			const said = vi.spyOn(toast, kind).mockImplementation(() => '');
			const late = held();
			const whole = {
				name: 'Muster Versicherung',
				conditions: { all: [cond('contact', 'present')], not: false },
				actions: [{ type: 'force_review' as const, reason: 'Vertrag' }]
			};
			const api = fakeApi({
				...masterData(),
				...previewRoutes(),
				'GET /api/v1/rules/r1': () => rule(whole),
				'GET /api/v1/rules/r2': () => rule({ id: 'r2', name: 'Muster Stadtwerke' }),
				'PUT /api/v1/rules/r1': late.route
			});
			vi.stubGlobal('fetch', api);
			render(Page);
			await userEvent.type(await screen.findByDisplayValue('Muster Versicherung'), ' AG');
			await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
			await waitFor(() => expect(late.asked).toBe(1));

			goTo('/ui/rules/r2/edit', { id: 'r2' });
			expect(await screen.findByDisplayValue('Muster Stadtwerke')).toBeTruthy();
			late.answer(answer());
			await settled(api);
			expect(goto).not.toHaveBeenCalled();
			expect(said).toHaveBeenCalledExactlyOnceWith(text());
			expect(screen.queryByText('taken')).toBeNull();
		}
	);
});
