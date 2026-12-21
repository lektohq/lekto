// How often a channel is looked into and what an item no rule takes brings in, as the dialog of a
// mailbox and of an intake folder hold them.
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import ChannelSchedule from './ChannelSchedule.svelte';

const PEOPLE = [
	{ id: 'erika', username: 'erika', display_name: 'Erika', active: true },
	{ id: 'max', username: 'max', display_name: 'Max', active: false }
];

function schedule(interval: string, fallback: string) {
	const props = $state({
		id: 'channel',
		interval,
		fallback,
		users: PEOPLE,
		fallbackHint: 'Was ohne Regel geschieht.'
	});
	render(ChannelSchedule, props);
	return props;
}

const intervalField = () => screen.getByLabelText(m.mail_interval());
const fallbackField = () => screen.getByLabelText(m.mail_fallback());

describe('the schedule of a channel', () => {
	it('chooses how often, with the channel’s own interval among the offered ones', async () => {
		const user = userEvent.setup();
		const props = schedule('7', 'nothing');
		expect(intervalField().id).toBe('channel-interval');
		expect(selectedValue(intervalField())).toBe('7');
		expect((await optionsOf(intervalField())).map((option) => option.value)).toEqual([
			'1',
			'5',
			'7',
			'15',
			'30',
			'60',
			'180',
			'720',
			'1440'
		]);
		await choose(user, intervalField(), '15');
		expect(props.interval).toBe('15');
	});

	it('takes nothing, or everything for an active person or the one chosen already', async () => {
		const user = userEvent.setup();
		const props = schedule('5', 'nothing');
		expect(fallbackField().id).toBe('channel-fallback');
		expect((await optionsOf(fallbackField())).map((option) => option.value)).toEqual([
			'nothing',
			'erika'
		]);
		await choose(user, fallbackField(), 'erika');
		expect(props.fallback).toBe('erika');
		await choose(user, fallbackField(), 'nothing');
		expect(props.fallback).toBe('nothing');
		props.fallback = 'max';
		await Promise.resolve();
		expect((await optionsOf(fallbackField())).map((option) => option.value)).toEqual([
			'nothing',
			'erika',
			'max'
		]);
	});
});
