import { render } from '@testing-library/svelte';
import { expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';
import RuleEffectChange from './RuleEffectChange.svelte';

const lookup = lookupOf({
	tags: [
		{ id: 't1', name: 'Haushalt' },
		{ id: 't2', name: 'Steuer' },
		{ id: 't3', name: 'Reise' }
	]
});

it('tells the tags a rule adds and those it takes, not those that stay', () => {
	const props = { field: 'tags', old: ['t1', 't2'], next: ['t2', 't3'], lookup };
	const { container } = render(RuleEffectChange, props);
	const said = container.textContent?.replace(/\s+/g, ' ');
	expect(said).toContain(`${m.rule_change_added()} + Reise`);
	expect(said).toContain(`${m.rule_change_removed()} − Haushalt`);
	expect(said).not.toContain('Steuer');
});
