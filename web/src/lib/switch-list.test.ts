// A list whose entries are switched in their rows: a switch beside the lists on their way, and
// several at once.
import { describe, expect, it } from 'vitest';
import { SwitchList } from '#lib/switch-list.svelte.ts';
import { held } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';

type Entry = { id: string; enabled: boolean };
const on = (id: string): Entry => ({ id, enabled: true });
const off = (id: string): Entry => ({ id, enabled: false });

/** A list whose reads are answered by hand. */
function listed() {
	const reads = held();
	return { reads, list: new SwitchList(reads.route as () => Promise<Entry[]>) };
}

describe('a list whose entries are switched in their rows', () => {
	it('keeps what a switch made of an entry, and reads the list asked for before it anew', async () => {
		const { reads, list } = listed();
		void list.load();
		reads.answer([on('c1')]);
		await settled();
		void list.load(); // an event: asked before the switch, answered after it
		await list.switch('c1', async () => off('c1'));
		reads.answer([on('c1')], 1);
		await settled();
		expect(list.items).toEqual([off('c1')]);
		expect(reads.asked).toBe(3);
		reads.answer([off('c1'), on('c2')], 2);
		await settled();
		expect(list.items).toEqual([off('c1'), on('c2')]);
	});

	it('is not read again where none was on its way', async () => {
		const { reads, list } = listed();
		void list.load();
		reads.answer([on('c1')]);
		await settled();
		await list.switch('c1', async () => off('c1'));
		expect(list.items).toEqual([off('c1')]);
		expect(reads.asked).toBe(1);
	});

	it('counts a list on its way where the switch failed', async () => {
		const { reads, list } = listed();
		void list.load();
		await list.switch('c1', async () => null);
		expect(reads.asked).toBe(1);
		reads.answer([on('c1')]);
		await settled();
		expect(list.items).toEqual([on('c1')]);
	});

	it('shows what was saved at once and reads the list anew, for a new entry too', async () => {
		const { reads, list } = listed();
		void list.load();
		reads.answer([on('c1'), on('c2')]);
		await settled();

		list.saved(off('c2'));
		expect(list.items).toEqual([on('c1'), off('c2')]);
		expect(reads.asked).toBe(2);
		reads.answer([on('c1'), off('c2')], 1);

		list.saved(null); // a new one: only the list knows it
		expect(reads.asked).toBe(3);
		reads.answer([on('c1'), off('c2'), on('c3')], 2);
		await settled();
		expect(list.items).toEqual([on('c1'), off('c2'), on('c3')]);
	});

	it('holds each switch until its own answer', async () => {
		const list = new SwitchList<Entry>(async () => []);
		const slow = Promise.withResolvers<Entry | null>();
		const first = list.switch('c1', async () => null);
		const second = list.switch('c2', () => slow.promise);
		expect([...list.busy]).toEqual(['c1', 'c2']);
		await first;
		expect([...list.busy]).toEqual(['c2']);
		slow.resolve(null);
		await second;
		expect([...list.busy]).toEqual([]);
	});

	it('tells what it reads beside the list whether it still counts', async () => {
		const answers = [Promise.withResolvers<Entry[]>(), Promise.withResolvers<Entry[]>()];
		const beside: string[] = [];
		let asked = 0;
		const list = new SwitchList<Entry>(async (current) => {
			const mine = asked++;
			const found = await answers[mine].promise;
			if (current()) beside.push(found[0].id);
			return found;
		});
		const loads = [list.load(), list.load()];
		answers[1].resolve([on('c2')]);
		await loads[1];
		answers[0].resolve([on('c1')]);
		await loads[0];
		expect(beside).toEqual(['c2']);
		expect(list.items).toEqual([on('c2')]);
	});

	it('stays below the problem of a later read, which goes once one succeeds', async () => {
		let down = false;
		const list = new SwitchList<Entry>(async () => {
			if (down) throw new TypeError('Failed to fetch');
			return [on('c1')];
		});
		await list.load();
		down = true;
		await list.load();
		expect(list.problem).not.toBeNull();
		expect(list.items).toEqual([on('c1')]);
		down = false;
		const again = list.load();
		expect(list.problem).not.toBeNull();
		await again;
		expect(list.problem).toBeNull();
	});
});
