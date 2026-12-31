// The rules of the intake channels of one kind, a section per channel.
import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { SwitchList } from '#lib/switch-list.svelte.ts';
import { settled } from '#lib/testing/time.ts';
import ChannelRulesList from './ChannelRulesList.svelte';

type Rule = { id: string; name: string; enabled: boolean; disabled_reason: null; channel: string };
const rule = (id: string, name: string, channel: string): Rule => ({
	id,
	name,
	channel,
	enabled: true,
	disabled_reason: null
});
/** A channel that leaves what no rule takes, or files it all for `everythingFor`. */
const channel = (id: string, name: string, everythingFor: string | null = null) => ({
	id,
	name,
	fallback: everythingFor ? ('everything' as const) : ('nothing' as const),
	fallback_user_id: everythingFor
});

async function shown() {
	const list = new SwitchList<Rule>(async () => [
		rule('r1', 'Strom', 'm1'),
		rule('r2', 'Wasser', 'm2')
	]);
	await list.load();
	const answer = Promise.withResolvers<Rule>();
	render(ChannelRulesList, {
		kind: 'mail',
		channels: [channel('m1', 'Household'), channel('m2', 'Office', 'erika')],
		list: list as never,
		channelOf: (entry: { id: string }) => (entry as Rule).channel,
		channelHref: () => '/ui/system',
		summaryOf: () => '',
		userName: (id: string | null) => (id === 'erika' ? 'Erika Mustermann' : ''),
		texts: {
			none: 'none',
			newChannel: 'new',
			section: (name: string) => name,
			toChannel: 'open',
			newFor: (name: string) => `new for ${name}`,
			fallbackChange: 'change'
		},
		onswitch: () => answer.promise
	});
	return { answer };
}

const section = (name: string) => within(screen.getByRole('region', { name }));

describe('the rules of the channels of one kind', () => {
	it('lists each rule under its own channel', async () => {
		await shown();
		expect(section('Household').getByText('Strom')).toBeTruthy();
		expect(section('Household').queryByText('Wasser')).toBeNull();
		expect(section('Office').getByText('Wasser')).toBeTruthy();
		expect(section('Office').queryByText('Strom')).toBeNull();
	});

	it('says of each channel what becomes of that which no rule takes', async () => {
		await shown();
		expect(section('Household').getByText(m.mail_rules_fallback_nothing())).toBeTruthy();
		expect(
			section('Office').getByText(m.mail_rules_fallback_everything({ name: 'Erika Mustermann' }))
		).toBeTruthy();
	});

	it('shows a rule as its switch left it', async () => {
		const { answer } = await shown();
		await userEvent.click(
			screen.getByRole('switch', { name: m.rule_switch_off({ name: 'Strom' }) })
		);
		answer.resolve({ ...rule('r1', 'Strom', 'm1'), enabled: false });
		await settled();
		expect(screen.getByRole('switch', { name: m.rule_switch_on({ name: 'Strom' }) })).toBeTruthy();
		expect(
			screen.getByRole('switch', { name: m.rule_switch_off({ name: 'Wasser' }) })
		).toBeTruthy();
	});
});
