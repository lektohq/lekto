// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { waitFor } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { centre, DOWNWARD_FADE, downwards, reveal, sideways, SIDEWAYS_FADE } from './sideways.ts';

/** A row of `scrollWidth` in a room of `clientWidth`. */
function row(scrollWidth: number, clientWidth: number) {
	const room = document.createElement('div');
	Object.defineProperties(room, {
		scrollWidth: { value: scrollWidth, configurable: true },
		clientWidth: { value: clientWidth, configurable: true }
	});
	room.innerHTML = '<a>one</a><a aria-current="page">two</a>';
	document.body.append(room);
	return room;
}

const marks = (room: HTMLElement) => [
	room.hasAttribute('data-more-start'),
	room.hasAttribute('data-more-end')
];

afterEach(() => document.body.replaceChildren());

describe('a row that scrolls sideways', () => {
	it('marks the edges that have more behind them, as it scrolls', () => {
		const room = row(300, 100);
		const stop = sideways(room) as () => void;
		expect(marks(room)).toEqual([false, true]);
		room.scrollLeft = 80;
		room.dispatchEvent(new Event('scroll'));
		expect(marks(room)).toEqual([true, true]);
		room.scrollLeft = 200;
		room.dispatchEvent(new Event('scroll'));
		expect(marks(room)).toEqual([true, false]);
		stop();
		room.scrollLeft = 0;
		room.dispatchEvent(new Event('scroll'));
		expect(marks(room)).toEqual([true, false]);
	});

	it('marks the edges anew as what stands in it changes its size or its number', async () => {
		const observed = new Set<Element>();
		let heard = () => {};
		vi.stubGlobal(
			'ResizeObserver',
			class {
				constructor(measure: () => void) {
					heard = measure;
				}
				observe = (element: Element) => observed.add(element);
				disconnect = () => observed.clear();
			}
		);
		const room = row(100, 100);
		const long = (scrollWidth: number) =>
			Object.defineProperty(room, 'scrollWidth', { value: scrollWidth, configurable: true });
		sideways(room);
		expect(marks(room)).toEqual([false, false]);
		// An entry grows, which the room's own size does not show.
		long(300);
		if (observed.has(room.firstElementChild!)) heard();
		expect(marks(room)).toEqual([false, true]);
		long(100);
		room.lastElementChild!.remove();
		await waitFor(() => expect(marks(room)).toEqual([false, false]));
	});

	it('marks nothing where all of it fits', () => {
		const room = row(100, 100);
		sideways(room);
		expect(marks(room)).toEqual([false, false]);
	});

	it('brings the chosen one to the middle, and marks the edges anew', () => {
		const room = row(300, 100);
		sideways(room);
		const chosen = room.querySelector<HTMLElement>('[aria-current="page"]')!;
		Object.defineProperties(chosen, {
			offsetLeft: { value: 150 },
			offsetWidth: { value: 40 }
		});
		centre(room, '[aria-current="page"]');
		// 150 − (100 − 40) / 2
		expect(room.scrollLeft).toBe(120);
		expect(marks(room)).toEqual([true, true]);
		centre(room, '[aria-pressed="true"]');
		expect(room.scrollLeft).toBe(120);
	});

	it('fades each marked edge', () => {
		expect(SIDEWAYS_FADE).toContain('data-more-end:[mask-image:');
		expect(SIDEWAYS_FADE).toContain('data-more-start:[mask-image:');
	});
});

/** A column of `scrollHeight` in a room of `clientHeight`, its chosen one at `top` from the
 * room's top edge as it shows now. */
function column(scrollHeight: number, clientHeight: number, top: number) {
	const room = document.createElement('ul');
	Object.defineProperties(room, {
		scrollHeight: { value: scrollHeight, configurable: true },
		clientHeight: { value: clientHeight, configurable: true }
	});
	room.innerHTML = '<li><a>one</a></li><li><a aria-current="page">two</a></li>';
	document.body.append(room);
	const chosen = room.querySelector<HTMLElement>('[aria-current="page"]')!;
	chosen.getBoundingClientRect = () => new DOMRect(0, top, 200, 36);
	return room;
}

describe('a column that scrolls downwards', () => {
	it('marks the edges that have more behind them, as it scrolls', () => {
		const room = column(600, 200, 0);
		downwards(room);
		expect(marks(room)).toEqual([false, true]);
		room.scrollTop = 400;
		room.dispatchEvent(new Event('scroll'));
		expect(marks(room)).toEqual([true, false]);
		expect(DOWNWARD_FADE).toContain('data-more-end:[mask-image:linear-gradient(to_bottom');
	});

	it('brings the chosen one to the middle where it is hidden or under a fade', () => {
		const hidden = column(600, 200, 300);
		downwards(hidden);
		reveal(hidden, '[aria-current="page"]');
		// 300 − (200 − 36) / 2
		expect(hidden.scrollTop).toBe(218);
		expect(marks(hidden)).toEqual([true, true]);
		// Within the lowest 15 %, which fade while more follows.
		const faded = column(600, 200, 150);
		reveal(faded, '[aria-current="page"]');
		expect(faded.scrollTop).toBe(68);
		// Within the uppermost, once something is above it.
		const passed = column(600, 200, 10);
		passed.scrollTop = 200;
		reveal(passed, '[aria-current="page"]');
		expect(passed.scrollTop).toBe(128);
	});

	it('leaves the column where the chosen one shows clear of the fades', () => {
		const room = column(600, 200, 60);
		reveal(room, '[aria-current="page"]');
		expect(room.scrollTop).toBe(0);
		reveal(room, '[aria-pressed="true"]');
		reveal(null, '[aria-current="page"]');
		expect(room.scrollTop).toBe(0);
	});
});
