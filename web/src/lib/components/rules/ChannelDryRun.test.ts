import { cleanup, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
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

/** The dry run over `items` of a rule that does `doing`, switched on unless `enabled` is false. */
function show(items: DryRunItem[], { enabled = true, doing = ['Für Erika Mustermann'] } = {}) {
	const onswitchon = vi.fn();
	render(ChannelDryRun, {
		items,
		enabled,
		busy: false,
		doing,
		texts: TEXTS,
		ruleHref: (id: string) => `/rules/${id}`,
		row,
		onswitchon
	});
	return { onswitchon };
}

/** The group whose head says `text`. */
const group = (text: string) => within(screen.getByText(text).closest('section')!);

describe('the dry run of the rule of an intake channel', () => {
	it('shows what the rule does also where two of its actions read the same', () => {
		// Two actions with one text are two rows, not a duplicate key that breaks the page.
		show([ITEM], { doing: ['Für Erika Mustermann', 'Für Erika Mustermann'] });
		expect(screen.getAllByText('Für Erika Mustermann')).toHaveLength(2);
		expect(screen.getByText('f1')).toBeTruthy();
	});

	it('tells what it takes at the next run from what is already dealt with', () => {
		show([ITEM, { ...ITEM, id: 'f2', waiting: false }, { ...ITEM, id: 'f3', waiting: false }]);
		expect(screen.getByText('1 beim nächsten Lauf')).toBeTruthy();
		expect(group(TEXTS.next).getByText('f1')).toBeTruthy();
		expect(group(m.mail_rule_group_done()).getByText('f2')).toBeTruthy();
		expect(group(m.mail_rule_group_done()).getByText('f3')).toBeTruthy();
	});

	it('names the rule before it only for what its own conditions hold for', () => {
		const other = { ...ITEM, decider: 'other' as const, rule: 'Bank', rule_id: 'r2' };
		show([other, { ...other, id: 'f2', matches: false }]);
		const before = group(m.mail_rule_before({ name: 'Bank' }));
		expect(before.getByText('f1')).toBeTruthy();
		expect(before.getByText('1 Dateien')).toBeTruthy();
		expect(screen.queryByText('f2')).toBeNull();
		// The rule takes none of them itself, yet there is something to show.
		expect(screen.queryByText('Keine der 2 Dateien')).toBeNull();
	});

	it('folds a group and unfolds it again', async () => {
		show([ITEM]);
		const head = (name: string) => screen.getByRole('button', { name });
		expect(head(m.rule_group_fold()).getAttribute('aria-expanded')).toBe('true');
		await userEvent.click(head(m.rule_group_fold()));
		expect(screen.queryByText('f1')).toBeNull();
		expect(head(m.rule_group_unfold()).getAttribute('aria-expanded')).toBe('false');
		await userEvent.click(head(m.rule_group_unfold()));
		expect(screen.getByText('f1')).toBeTruthy();
	});

	it('offers to switch the rule on while it is paused, and only then', async () => {
		const { onswitchon } = show([ITEM], { enabled: false });
		await userEvent.click(screen.getByRole('button', { name: m.mail_rule_switch_on() }));
		expect(onswitchon).toHaveBeenCalledOnce();
		cleanup();
		show([ITEM]);
		expect(screen.queryByRole('button', { name: m.mail_rule_switch_on() })).toBeNull();
	});
});
