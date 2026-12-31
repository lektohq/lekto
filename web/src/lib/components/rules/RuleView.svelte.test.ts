import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { describeDate, describeCondition } from '#lib/rules/describe.ts';
import { dateFromApi, newCondition, type ReadDefinition } from '#lib/rules/model.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import RuleView from './RuleView.svelte';

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	fields: [],
	spaces: [],
	users: []
});

function version(conditions: ReadDefinition['conditions']): ReadDefinition {
	return {
		name: 'Tax',
		priority: 100,
		triggers: ['ingest'],
		date: null,
		conditions,
		actions: [{ type: 'set_title', template: 'Tax' }]
	};
}

describe('a version of a rule', () => {
	it('says an update dropped its conditions where they would stand, and keeps its actions', () => {
		render(RuleView, { definition: version(null), lookup });
		expect(screen.getByText(m.rule_conditions_dropped())).toBeTruthy();
		expect(screen.getByText('Tax')).toBeTruthy();
	});

	it('says an update dropped the conditions of a condition step where they would stand', () => {
		const channel = { field: 'channel' as const, op: 'is' as const, value: 'api' };
		const conditions = { all: [{ ...channel, case_sensitive: false }], not: false };
		const emptied: ReadDefinition = {
			...version(conditions),
			actions: [
				{ type: 'condition', conditions: null },
				{ type: 'set_title', template: 'Tax' }
			]
		};
		render(RuleView, { definition: emptied, lookup });
		const dropped = screen.getByText(m.rule_conditions_dropped());
		expect(dropped.closest('li')?.textContent).toContain(m.rule_action_condition());
		expect(screen.getByText('Tax')).toBeTruthy();
	});

	it('shows its conditions otherwise', () => {
		const channel = { field: 'channel' as const, op: 'is' as const, value: 'api' };
		const conditions = { all: [{ ...channel, case_sensitive: false }], not: false };
		render(RuleView, { definition: version(conditions), lookup });
		const shown = { ...newCondition('channel'), value: channel.value };
		expect(screen.getByText(describeCondition(shown, lookup))).toBeTruthy();
		expect(screen.queryByText(m.rule_conditions_dropped())).toBeNull();
	});

	it('shows the conditions of a group, and of a condition step its own', () => {
		const from = (value: string) => ({
			field: 'channel' as const,
			op: 'is' as const,
			value,
			case_sensitive: false
		});
		const text = (value: string) =>
			screen.getByText(describeCondition({ ...newCondition('channel'), value }, lookup));
		const group = { any: [from('api'), from('web')], not: false };
		const conditions = { all: [group], not: false };
		const step = { type: 'condition' as const, conditions: { all: [from('mail')], not: false } };
		render(RuleView, { definition: { ...version(conditions), actions: [step] }, lookup });
		expect(text('api').parentElement).toBe(text('web').parentElement);
		const own = text('mail').parentElement!.closest('li')!;
		expect(own.textContent).toContain(m.rule_action_condition());
	});

	it('says when a rule by date runs, by its date and not only by its trigger', () => {
		const date = { base: 'added' as const, shift: { count: 3, unit: 'days' as const } };
		render(RuleView, {
			definition: { ...version({ all: [], not: false }), triggers: ['date'], date },
			lookup
		});
		expect(screen.getByText(describeDate(dateFromApi(date), lookup))).toBeTruthy();
		expect(screen.queryByText(m.rule_trigger_date())).toBeNull();
	});
});
