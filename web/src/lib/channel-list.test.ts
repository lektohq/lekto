// The list of the intake channels of one kind: a switch beside the lists on their way, and
// several at once.
import { describe, expect, it, vi } from 'vitest';
import { ChannelList } from '#lib/channel-list.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { held } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';

type Channel = { id: string; enabled: boolean };
const on = (id: string): Channel => ({ id, enabled: true });
const off = (id: string): Channel => ({ id, enabled: false });

describe('the list of the intake channels', () => {
	it('keeps what a switch made of a channel, and reads the list asked for before it anew', async () => {
		const reads = held();
		const list = new ChannelList(reads.route as () => Promise<Channel[]>);
		void list.load();
		reads.answer([on('c1')]);
		await settled();
		void list.load(); // an event: asked before the switch, answered after it
		await list.switch('c1', async () => off('c1'));
		reads.answer([on('c1')], 1);
		await settled();
		expect(list.channels).toEqual([off('c1')]);
		expect(reads.asked).toBe(3);
		reads.answer([off('c1'), on('c2')], 2);
		await settled();
		expect(list.channels).toEqual([off('c1'), on('c2')]);
	});

	it('counts a list on its way where the switch failed', async () => {
		const reads = held();
		const list = new ChannelList(reads.route as () => Promise<Channel[]>);
		void list.load();
		await list.switch('c1', async () => null);
		expect(reads.asked).toBe(1);
		reads.answer([on('c1')]);
		await settled();
		expect(list.channels).toEqual([on('c1')]);
	});

	it('says why it could not be read, over what it held, until it is read again', async () => {
		const read = vi
			.fn<() => Promise<Channel[]>>()
			.mockResolvedValueOnce([on('c1')])
			.mockRejectedValueOnce(new TypeError('Failed to fetch'))
			.mockResolvedValueOnce([off('c1')]);
		const list = new ChannelList(read);
		await list.load();
		expect([list.channels, list.problem]).toEqual([[on('c1')], null]);
		await list.load();
		expect([list.channels, list.problem]).toEqual([[on('c1')], m.error_network()]);
		await list.load();
		expect([list.channels, list.problem]).toEqual([[off('c1')], null]);
	});

	it('holds each switch until its own answer', async () => {
		const list = new ChannelList<Channel>(async () => []);
		const slow = Promise.withResolvers<Channel | null>();
		const first = list.switch('c1', async () => null);
		const second = list.switch('c2', () => slow.promise);
		expect([...list.busy]).toEqual(['c1', 'c2']);
		await first;
		expect([...list.busy]).toEqual(['c2']);
		slow.resolve(null);
		await second;
		expect([...list.busy]).toEqual([]);
	});
});
