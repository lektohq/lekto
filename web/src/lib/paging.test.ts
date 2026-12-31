import { waitFor } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { PagedList, Pager } from './paging.svelte.ts';

const pages: Record<string, { items: number[]; next: string | null }> = {
	start: { items: [1, 2], next: 'two' },
	two: { items: [3], next: null }
};

function list(fail = false) {
	return new PagedList<number>(async (after) => {
		if (fail) throw new Error('boom');
		return pages[(after as string | null) ?? 'start'];
	});
}

describe('PagedList', () => {
	it('loads page by page', async () => {
		const items = list();
		await items.reload();
		expect(items.items).toEqual([1, 2]);
		expect(items.hasMore).toBe(true);
		await items.more();
		expect(items.items).toEqual([1, 2, 3]);
		expect(items.hasMore).toBe(false);
	});

	it('knows when it is empty', async () => {
		const items = new PagedList<number>(async () => ({ items: [], next: null }));
		expect(items.empty).toBe(false);
		await items.reload();
		expect(items.empty).toBe(true);
	});

	it('keeps the error', async () => {
		const items = list(true);
		await items.reload();
		expect(items.error).toBeInstanceOf(Error);
		expect(items.empty).toBe(false);
	});

	it('refreshes the pages shown without emptying the list', async () => {
		const items = list();
		await items.reload();
		await items.more();
		expect(await items.refresh()).toBe(true);
		expect(items.items).toEqual([1, 2, 3]);
	});

	it('takes the number of items from the page that says it, not from one that does not', async () => {
		let total = 3;
		const items = new PagedList<number>(async (after) =>
			after ? { items: [3], next: null } : { items: [1, 2], next: 'two', total }
		);
		await items.reload();
		await items.more();
		total = 4;
		await items.refresh();
		expect(items.total).toBe(4);
	});

	it('forgets the failure once a read of the pages shown came', async () => {
		let fail = true;
		const items = new PagedList<number>(async () => {
			if (fail) throw new Error('boom');
			return pages.start;
		});
		await items.reload();
		fail = false;
		await items.refresh();
		expect([items.items, items.error]).toEqual([[1, 2], null]);
	});

	it('starts over on reload', async () => {
		const items = list();
		await items.reload();
		await items.more();
		await items.reload();
		expect(items.items).toEqual([1, 2]);
	});

	/** A list without an end, two numbers to a page, from `start` on; its API is `down` or not,
	 * `asked` for what; `readings` are those of the pages shown it told of. */
	function endless() {
		const api = { down: false, start: 0, asked: [] as (string | number | null)[] };
		const readings: Promise<boolean>[] = [];
		const items = new PagedList<number>(
			async (after) => {
				api.asked.push(after);
				if (api.down) throw new Error('boom');
				const first = Number(after ?? api.start);
				return { items: [first, first + 1], next: first + 2 };
			},
			(reading) => readings.push(reading)
		);
		return { api, items, readings };
	}

	it('brings the page on its way when a refresh overtakes it, and no page more', async () => {
		const { items } = endless();
		await items.reload();
		const more = items.more();
		const refreshed = items.refresh();
		expect(items.loading).toBe(true);
		await Promise.all([more, refreshed]);
		expect(items.loading).toBe(false);
		expect(items.items).toEqual([0, 1, 2, 3]);
		await items.refresh();
		expect(items.items).toEqual([0, 1, 2, 3]);
		await items.more();
		await items.refresh();
		expect(items.items).toEqual([0, 1, 2, 3, 4, 5]);
	});

	it('reads the pages shown again with the next one asked for meanwhile', async () => {
		const { api, items } = endless();
		await items.reload();
		api.start = 10;
		const refreshed = items.refresh();
		expect(items.loading).toBe(false);
		const more = items.more();
		expect(items.loading).toBe(true);
		await Promise.all([refreshed, more]);
		expect(items.loading).toBe(false);
		expect(items.items).toEqual([10, 11, 12, 13]);
		// Nothing is read again now: the next page comes alone.
		api.asked.length = 0;
		await items.more();
		expect(api.asked).toEqual([14]);
	});

	it.each([
		['alone', false],
		['with the next one', true]
	])('reads the pages shown with the next one where they could not be read %s', async (_, more) => {
		const { api, items } = endless();
		await items.reload();
		api.start = 10;
		api.down = true;
		await Promise.all([items.refresh(), more && items.more()]);
		expect(items.items).toEqual([0, 1]);
		expect(items.error !== null).toBe(more);
		api.down = false;
		const again = items.more();
		expect([items.error, items.loading]).toEqual([null, true]);
		await again;
		expect(items.items).toEqual([10, 11, 12, 13]);
	});

	it('tells of each reading of the pages shown as it begins, whoever asked for it', async () => {
		const { items, readings } = endless();
		await items.reload();
		await items.more();
		expect(readings).toHaveLength(0);
		void items.refresh();
		expect(readings).toHaveLength(1);
		void items.more();
		expect(readings).toHaveLength(2);
		expect(await Promise.all(readings)).toEqual([false, true]);
		await items.more();
		expect(readings).toHaveLength(2);
	});

	it('starts over with the first page alone where it read the pages shown again', async () => {
		const { api, items } = endless();
		await items.reload();
		await items.more();
		const refreshed = items.refresh();
		await items.reload();
		expect(await refreshed).toBe(false);
		api.asked.length = 0;
		await items.more();
		expect(api.asked).toEqual([2]);
		expect(items.items).toEqual([0, 1, 2, 3]);
	});

	it('reads no further page for a refresh another one overtakes', async () => {
		const { api, items } = endless();
		await items.reload();
		await items.more();
		await items.more();
		api.asked.length = 0;
		const overtaken = items.refresh();
		expect(await items.refresh()).toBe(true);
		expect(await overtaken).toBe(false);
		expect(api.asked).toEqual([null, null, 2, 4]);
		expect(items.items).toEqual([0, 1, 2, 3, 4, 5]);
	});

	it('says that a page on its way did not come when a refresh overtakes it and fails', async () => {
		const { api, items } = endless();
		await items.reload();
		api.down = true;
		await Promise.all([items.more(), items.refresh()]);
		expect(items.error).toBeInstanceOf(Error);
		expect(items.loading).toBe(false);
		expect(items.items).toEqual([0, 1]);
	});

	it('keeps the list where the next page fails, and asks for that page again', async () => {
		const { api, items } = endless();
		await items.reload();
		api.down = true;
		await items.more();
		expect(items.items).toEqual([0, 1]);
		expect(items.error).toBeInstanceOf(Error);
		api.down = false;
		await items.more();
		expect(items.items).toEqual([0, 1, 2, 3]);
		expect(items.error).toBeNull();
		expect(api.asked).toEqual([null, 2, 2]);
	});

	it('forgets the page that failed when it starts over', async () => {
		const { api, items } = endless();
		await items.reload();
		api.down = true;
		await items.more();
		api.down = false;
		await items.reload();
		await items.refresh();
		expect(items.items).toEqual([0, 1]);
		expect(items.error).toBeNull();
	});

	it('keeps the list when a refresh fails', async () => {
		let fail = false;
		const items = new PagedList<number>(async () => {
			if (fail) throw new Error('boom');
			return pages.start;
		});
		await items.reload();
		fail = true;
		expect(await items.refresh()).toBe(false);
		expect(items.error).toBeNull();
		expect(items.items).toEqual([1, 2]);
	});

	it('says nothing of an older load that fails late', async () => {
		let fail = () => {};
		const paged = new PagedList<number>(async (after) => {
			if (after !== null) return pages.two;
			await new Promise<void>((_, reject) => (fail = () => reject(new Error('boom'))));
			return pages.start;
		});
		const slow = paged.reload();
		const failSlow = fail;
		const refreshed = paged.reload();
		failSlow();
		await slow;
		expect(paged.error).toBeNull();
		expect(paged.loading).toBe(true);
		fail();
		await refreshed;
		expect(paged.error).toBeInstanceOf(Error);
	});

	it('takes the total only from a page it keeps', async () => {
		let release: (() => void) | undefined;
		const paged = new PagedList<number>(async (after) => {
			if (after === null && release === undefined) {
				await new Promise<void>((resolve) => (release = resolve));
				return { items: [1], next: null, total: 1000 };
			}
			return { items: [2, 3], next: null, total: 2 };
		});
		const slow = paged.reload(); // the first answer is late ...
		await paged.reload(); // ... and this one wins
		expect(paged.total).toBe(2);
		release?.();
		await slow;
		expect(paged.total).toBe(2);
		expect(paged.items).toEqual([2, 3]);
	});
});

describe('Pager', () => {
	function pager() {
		const asked: [number, number][] = [];
		const items = Array.from({ length: 130 }, (_, index) => index);
		const paged = new Pager<number>(async (offset, limit) => {
			asked.push([offset, limit]);
			return { items: items.slice(offset, offset + limit), total: items.length };
		}, 50);
		return { paged, asked };
	}

	it('goes to a whole page, as an address may say 1.5', async () => {
		const { paged, asked } = pager();
		await paged.go(2.5);
		expect(paged.page).toBe(2);
		expect(asked.at(-1)).toEqual([50, 50]);
	});

	it('keeps the first item in view when the page size changes', async () => {
		const { paged, asked } = pager();
		await paged.go(2); // items 50 to 99
		await paged.resize(25);
		expect([paged.page, paged.size, paged.pages]).toEqual([3, 25, 6]);
		expect(paged.items[0]).toBe(50);
		await paged.go(4); // items 75 to 99
		await paged.resize(100);
		expect([paged.page, paged.pages]).toEqual([1, 2]);
		expect(asked.at(-1)).toEqual([0, 100]);
	});

	/** A pager of six items, two to a page, whose API is `down` or not. */
	function failing() {
		const api = { down: false };
		const paged = new Pager<number>(async (offset, limit) => {
			if (api.down) throw new Error('boom');
			return { items: [0, 1, 2, 3, 4, 5].slice(offset, offset + limit), total: 6 };
		}, 2);
		return { api, paged };
	}

	it.each([
		['another page', (paged: Pager<number>) => paged.go(2), [2, 3]],
		['more to a page', (paged: Pager<number>) => paged.resize(4), [0, 1, 2, 3]]
	] as const)(
		'says that %s did not come when a refresh overtakes it and fails',
		async (_, turn, there) => {
			const { api, paged } = failing();
			await paged.go(1);
			api.down = true;
			const turned = turn(paged);
			const refreshed = paged.refresh();
			expect(paged.loading).toBe(true);
			await Promise.all([turned, refreshed]);
			// The rows of before, and the word that they are not those asked for.
			expect(paged.items).toEqual([0, 1]);
			expect(paged.error).toBeInstanceOf(Error);
			expect(paged.loading).toBe(false);
			// A later refresh brings them.
			api.down = false;
			await paged.refresh();
			expect(paged.items).toEqual(there);
			expect(paged.error).toBeNull();
			// Now they are on screen: a refresh that fails says nothing.
			api.down = true;
			await paged.refresh();
			expect(paged.items).toEqual(there);
			expect(paged.error).toBeNull();
		}
	);

	it('counts the items it was told of, stays at page one and keeps what a quiet read cannot get', async () => {
		let fail = false;
		const answers: (() => void)[] = [];
		let held = false;
		const paged = new Pager<number>(async (offset, limit) => {
			if (held) await new Promise<void>((resolve) => answers.push(resolve));
			if (fail) throw new Error('boom');
			return { items: [0, 1, 2].slice(offset, offset + limit), total: 3 };
		}, 2);
		await paged.go(0);
		expect([paged.page, paged.items, paged.total]).toEqual([1, [0, 1], 3]);
		held = true;
		const next = paged.go(2);
		expect(paged.loading).toBe(true);
		answers.shift()!();
		await next;
		// A read after an event leaves the page as it is, shows nothing on the way and no failure.
		fail = true;
		const quiet = paged.refresh();
		expect(paged.loading).toBe(false);
		answers.shift()!();
		await quiet;
		expect([paged.items, paged.error]).toEqual([[2], null]);
	});

	it('says that the last page did not come when there are fewer now', async () => {
		let there = [0, 1, 2, 3, 4, 5];
		const paged = new Pager<number>(async (offset, limit) => {
			// The page beyond the last one answers, the last one fails.
			if (there.length < 6 && offset < there.length) throw new Error('boom');
			return { items: there.slice(offset, offset + limit), total: there.length };
		}, 2);
		await paged.go(3);
		there = [0, 1, 2];
		await paged.refresh();
		expect([paged.page, paged.items]).toEqual([2, [4, 5]]);
		expect(paged.error).toBeInstanceOf(Error);
	});

	it('drops the last page that comes late for a list that moved on', async () => {
		const answers: ((page: { items: string[]; total: number }) => void)[] = [];
		const paged = new Pager<string>(() => new Promise((resolve) => answers.push(resolve)), 2);
		const far = paged.go(9);
		answers[0]({ items: [], total: 4 });
		// The last page is asked for, and still on its way.
		await waitFor(() => expect(answers).toHaveLength(2));
		const first = paged.go(1);
		answers[2]({ items: ['new'], total: 1 });
		await first;
		answers[1]({ items: ['old'], total: 4 });
		await far;
		expect([paged.page, paged.items]).toEqual([1, ['new']]);
	});

	it('tries the page again that failed, not the first', async () => {
		const { api, paged } = failing();
		await paged.go(1);
		api.down = true;
		await paged.go(3);
		expect(paged.error).toBeInstanceOf(Error);
		api.down = false;
		await paged.retry();
		expect([paged.page, paged.items]).toEqual([3, [4, 5]]);
		expect(paged.error).toBeNull();
	});

	it('asks nothing for the size it has', async () => {
		const { paged, asked } = pager();
		await paged.go(1);
		await paged.resize(50);
		expect(asked).toEqual([[0, 50]]);
	});
});
