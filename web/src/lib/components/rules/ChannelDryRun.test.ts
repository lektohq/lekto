import { render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import ChannelDryRun, { type DryRunItem, type DryRunTexts } from './ChannelDryRun.svelte';

const TEXTS: DryRunTexts = {
	count: (count) => `${count} Dateien`,
	share: (taken, total) => `${taken} von ${total} Dateien`,
	waiting: (count) => `${count} beim nächsten Lauf`,
	next: 'beim nächsten Lauf',
	nothing: (count) => `Keine der ${count} Dateien`
};

const ITEM: DryRunItem = {
	id: 'f1',
	decider: 'rule',
	matches: true,
	rule: 'Post',
	rule_id: 'r1',
	waiting: true
};

const row = createRawSnippet<[DryRunItem]>((item) => ({
	render: () => `<p>${item().id}</p>`
}));

describe('the dry run of the rule of an intake channel', () => {
	it('shows what the rule does also where two of its actions read the same', () => {
		// Two actions with one text are two rows, not a duplicate key that breaks the page.
		render(ChannelDryRun, {
			items: [ITEM],
			enabled: true,
			busy: false,
			doing: ['Für Erika Mustermann', 'Für Erika Mustermann'],
			texts: TEXTS,
			ruleHref: (id: string) => `/rules/${id}`,
			row,
			onswitchon: vi.fn()
		});
		expect(screen.getAllByText('Für Erika Mustermann')).toHaveLength(2);
		expect(screen.getByText('f1')).toBeTruthy();
	});
});
