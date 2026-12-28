import { describe, expect, it, vi } from 'vitest';
import { CLICK_AFTER, LONG_PRESS, PageDrag, PULL, SLIP } from './page-drag.svelte.ts';
import { elapse, fakeTime } from '#lib/testing/time.ts';

/** How many pages stand below each other, how tall each is, and how much of them is shown. */
const PAGES = 40;
const TALL = 100;
const SHOWN = 400;

/** A stack of pages in an area that scrolls, and what is dragged on it. */
function stack() {
	const area = document.createElement('div');
	let top = 0;
	Object.defineProperty(area, 'scrollTop', {
		get: () => top,
		set: (next: number) => (top = Math.max(0, Math.min(next, PAGES * TALL - SHOWN)))
	});
	const box = (y: number, height: number) => () => new DOMRect(0, y, 200, height);
	area.getBoundingClientRect = box(0, SHOWN);
	const tiles = Array.from({ length: PAGES }, (_, index) => {
		const tile = document.createElement('div');
		tile.getBoundingClientRect = () => box(index * TALL - top, TALL)();
		return tile;
	});
	const move = vi.fn();
	const choose = vi.fn();
	const drag = new PageDrag({
		tiles: () => tiles,
		scroller: () => area,
		with: (key) => new Set([key]),
		move,
		choose
	});
	return { drag, area, tiles, move, choose };
}

type Point = { pointerType?: string; clientX: number; clientY: number };
const pointer = (type: string, at: Point) =>
	new PointerEvent(type, { button: 0, pointerType: 'mouse', bubbles: true, ...at });
const point = (type: string, at: Point) => window.dispatchEvent(pointer(type, at));

/** Take the page `key` at `y` with `pointerType`. */
function take({ drag, tiles }: ReturnType<typeof stack>, y: number, pointerType = 'mouse') {
	const event = pointer('pointerdown', { pointerType, clientX: 50, clientY: y });
	Object.defineProperty(event, 'target', { value: tiles[0] });
	drag.start(event, 'p');
}

describe('PageDrag', () => {
	it('scrolls on while a page is held at an edge, to a place out of sight at first', async () => {
		fakeTime();
		const on = stack();
		take(on, 200);
		point('pointermove', { clientX: 150, clientY: SHOWN - 2 });
		expect(on.drag.moving?.at).toBe(4);
		// Held still: the pages come by, and the place with them.
		await elapse(1000);
		expect(on.area.scrollTop).toBeGreaterThan(700);
		expect(on.drag.moving!.at).toBeGreaterThan(10);
		await elapse(10_000);
		point('pointerup', { clientX: 150, clientY: SHOWN - 2 });
		expect(on.move).toHaveBeenCalledExactlyOnceWith(new Set(['p']), PAGES);
	});

	it('scrolls back up at the top edge, for a finger that rested on the page too', async () => {
		fakeTime();
		const on = stack();
		on.area.scrollTop = 2000;
		take(on, 200, 'touch');
		await elapse(LONG_PRESS);
		point('pointermove', { pointerType: 'touch', clientX: 50, clientY: 2 });
		await elapse(5000);
		expect(on.area.scrollTop).toBe(0);
		expect(on.drag.moving?.at).toBe(0);
	});

	it('moves no page a mouse only trembled on: the click after it still chooses', () => {
		const on = stack();
		take(on, 50);
		point('pointermove', { clientX: 50, clientY: 50 + PULL - 1 });
		expect(on.drag.moving).toBeNull();
		point('pointerup', { clientX: 50, clientY: 50 + PULL - 1 });
		expect(on.move).not.toHaveBeenCalled();
		expect(on.drag.swallows).toBe(false);
	});

	it('lets a finger that moves on before it rested scroll, however long it stays', async () => {
		fakeTime();
		const on = stack();
		take(on, 50, 'touch');
		point('pointermove', { pointerType: 'touch', clientX: 50, clientY: 50 + SLIP + 1 });
		await elapse(LONG_PRESS);
		expect(on.drag.armed).toBe(false);
		point('pointermove', { pointerType: 'touch', clientX: 50, clientY: 350 });
		point('pointerup', { pointerType: 'touch', clientX: 50, clientY: 350 });
		expect(on.move).not.toHaveBeenCalled();
		expect(on.choose).not.toHaveBeenCalled();
	});

	it('chooses the page a finger rested on, and not once more by the click after it', async () => {
		fakeTime();
		const on = stack();
		take(on, 50, 'touch');
		await elapse(LONG_PRESS);
		point('pointerup', { pointerType: 'touch', clientX: 50, clientY: 50 });
		expect(on.choose).toHaveBeenCalledExactlyOnceWith('p');
		expect(on.move).not.toHaveBeenCalled();
		expect(on.drag.swallows).toBe(true);
		await elapse(CLICK_AFTER);
		expect(on.drag.swallows).toBe(false);
	});

	it('stays where it is away from the edges, and once the page is let go', async () => {
		fakeTime();
		const on = stack();
		on.area.scrollTop = 1000;
		take(on, 200);
		point('pointermove', { clientX: 50, clientY: 220 });
		await elapse(1000);
		expect(on.area.scrollTop).toBe(1000);
		point('pointermove', { clientX: 50, clientY: SHOWN });
		point('pointerup', { clientX: 50, clientY: SHOWN });
		await elapse(1000);
		expect(on.area.scrollTop).toBe(1000);
		expect(on.drag.moving).toBeNull();
	});
});
