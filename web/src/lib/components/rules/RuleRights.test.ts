// What the row of a rule in a list and the head of its page offer to whom.
import { render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import RuleHeader from './RuleHeader.svelte';
import RuleListRow from './RuleListRow.svelte';

const name = 'Muster Telefon';
const theSwitch = () => screen.queryByRole('switch');
const editLink = () => screen.queryByRole('link', { name: m.rule_edit_title({ name }) });

describe('the row of a rule', () => {
	it.each([
		['offers the switch and the pencil to who may change it', true],
		['only tells who may not change it whether it is on', false]
	])('%s', (_what, canChange) => {
		render(RuleListRow, {
			href: '/rules/r1',
			editHref: '/rules/r1/edit',
			name,
			enabled: true,
			canChange,
			onswitch: vi.fn(),
			summary: createRawSnippet(() => ({ render: () => '<span>x</span>' }))
		});
		expect(theSwitch() !== null).toBe(canChange);
		expect(editLink() !== null).toBe(canChange);
		expect(screen.queryByText(m.rule_on()) !== null).toBe(!canChange);
	});
});

describe('the head of the page of a rule', () => {
	it.each([
		[true, true],
		[true, false],
		[false, true],
		[false, false]
	])('offers what the rights allow: change %s, apply %s', (canChange, canApply) => {
		render(RuleHeader, {
			title: name,
			back: { href: '/rules', label: 'x' },
			rule: { name, enabled: true, priority: 100 },
			canChange,
			canApply,
			editHref: '/rules/r1/edit',
			applyHref: '/rules/r1/apply',
			onswitch: vi.fn(),
			ondelete: vi.fn()
		});
		expect(theSwitch() !== null).toBe(canChange);
		expect(screen.queryByRole('link', { name: m.rule_edit() }) !== null).toBe(canChange);
		expect(screen.queryByRole('button', { name: m.rule_delete({ name }) }) !== null).toBe(
			canChange
		);
		expect(screen.queryByRole('link', { name: m.rule_dry_run() }) !== null).toBe(canApply);
	});
});
