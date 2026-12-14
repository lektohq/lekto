// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { dateFromApi } from '#lib/rules/model.ts';
import { describeDate } from '#lib/rules/describe.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi } from '#lib/testing/api.ts';
import { fieldOf, lookupOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

type Rule = components['schemas']['RuleOut'];

const DUE = fieldOf({ id: 'due', name: 'Kündbar bis', key: 'kuendbar_bis', data_type: 'date' });

const rule = (changes: Partial<Rule>): Rule =>
	({
		name: 'Regel',
		priority: 100,
		triggers: ['ingest'],
		date: null,
		conditions: { all: [], not: false },
		actions: [],
		id: 'r1',
		scope: 'global',
		space_id: null,
		version: 1,
		enabled: true,
		disabled_reason: null,
		dates_since: null,
		managed_by_document_type_id: null,
		...changes
	}) as Rule;

function start(rules: Rule[]) {
	vi.stubGlobal(
		'fetch',
		fakeApi({
			'GET /api/v1/rules': () => rules,
			'GET /api/v1/users': () => [],
			'GET /api/v1/spaces': () => [],
			'GET /api/v1/fields': () => [DUE]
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
			shift: { count: -14, unit: 'days' as const }
		};
		start([
			rule({ id: 'r1', name: 'Kündigen', triggers: ['date'], date }),
			rule({ id: 'r2', name: 'Eingang', triggers: ['ingest'] })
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
});
