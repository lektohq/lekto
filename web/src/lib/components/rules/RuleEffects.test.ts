import { render, screen } from '@testing-library/svelte';
import { expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';
import RuleEffects from './RuleEffects.svelte';

const lookup = lookupOf({
	tags: [
		{ id: 't1', name: 'Haushalt' },
		{ id: 't2', name: 'Steuer' }
	]
});
const lines = () =>
	screen.getAllByRole('listitem').map((line) => line.textContent?.replace(/\s+/g, ' ').trim());

it('tells each tag a rule adds or removes, as the API names them one by one', () => {
	const effects = [
		{ field: 'tags', old: null, new: 't1' },
		{ field: 'tags', old: 't2', new: null }
	];
	render(RuleEffects, { effects, lookup });
	expect(lines()).toEqual([
		`${m.field_tags()}: ${m.value_unset()} → Haushalt`,
		`${m.field_tags()}: Steuer → ${m.value_unset()}`
	]);
});

it('tells each review a rule asks for', () => {
	const review = (reason: string) => ({
		field: 'review',
		kind: 'review' as const,
		reason,
		reasons: []
	});
	const notes = [review('Betrag prüfen'), review('Frist prüfen')];
	render(RuleEffects, { effects: [], notes, lookup });
	expect(lines()).toEqual([
		`${m.field_review()}: Betrag prüfen`,
		`${m.field_review()}: Frist prüfen`
	]);
});
