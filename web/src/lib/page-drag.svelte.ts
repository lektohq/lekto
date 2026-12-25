/**
 * Moving the pages of the stack by dragging (web/DESIGN.md, "Page stack"): a mouse at once, a
 * finger after resting on the page; one that moves before that scrolls, one that rests and
 * lets go chooses the page. Held near the top or the bottom of what scrolls, the pages scroll
 * on, so that a page reaches every place in one go.
 */

/** How long a finger rests on a page before it can be moved, in milliseconds. */
export const LONG_PRESS = 400;
/** How far a finger may slip while it rests, in pixels: further, and it scrolls. */
export const SLIP = 8;
/** How far a page is pulled before it moves, in pixels. */
export const PULL = 6;
/** How long after letting go a click still belongs to the move, in milliseconds. */
export const CLICK_AFTER = 50;
/** How near the top or the bottom of what scrolls a page is held for it to scroll, in pixels. */
export const EDGE = 64;
/** How fast it scrolls there, right at the edge, in pixels a second. */
export const ROLL = 900;
/** The longest time between two frames that counts, in milliseconds: after a pause no jump. */
const LONGEST_FRAME = 50;

export class PageDrag {
	/** The pages being moved and the place before which they would land; null: none. */
	moving = $state<{ keys: ReadonlySet<string>; at: number } | null>(null);
	#press: { key: string; x: number; y: number; touch: boolean; armed: boolean } | null = null;
	#timer: ReturnType<typeof setTimeout> | undefined;
	#swallow = false;
	/** Where the pointer is while a page moves, and what scrolls the pages. */
	#point = { x: 0, y: 0 };
	#area: Element | null = null;
	#frame = 0;
	#before = 0;

	constructor(
		private readonly stack: {
			/** The pages' tiles, in their order. */
			tiles: () => readonly Element[];
			/** What scrolls them; null: nothing does. */
			scroller: () => Element | null;
			/** The pages that move with the one of `key`. */
			with: (key: string) => ReadonlySet<string>;
			move: (keys: ReadonlySet<string>, at: number) => void;
			choose: (key: string) => void;
		}
	) {}

	/** Whether a click now is what a move or a long press left behind, no choice. */
	get swallows(): boolean {
		return this.#swallow;
	}

	/** Whether a finger is on a page: no menu of the browser for it. */
	get touched(): boolean {
		return this.#press?.touch ?? false;
	}

	/** Whether a finger rested on a page: its moves drag, they do not scroll. */
	get armed(): boolean {
		return this.#press?.armed ?? false;
	}

	start(event: PointerEvent, key: string): void {
		if (event.button !== 0 || (event.target as HTMLElement).closest('input, button')) return;
		const touch = event.pointerType === 'touch';
		const press = { key, x: event.clientX, y: event.clientY, touch, armed: !touch };
		this.#press = press;
		if (touch) this.#timer = setTimeout(() => (press.armed = true), LONG_PRESS);
		window.addEventListener('pointermove', this.#move);
		window.addEventListener('pointerup', this.#drop);
		window.addEventListener('pointercancel', this.release);
	}

	#move = (event: PointerEvent): void => {
		const press = this.#press;
		if (!press) return;
		if (!this.moving) {
			const distance = Math.hypot(event.clientX - press.x, event.clientY - press.y);
			if (!press.armed) {
				if (distance > SLIP) this.release();
				return;
			}
			if (distance < PULL) return;
		}
		this.#point = { x: event.clientX, y: event.clientY };
		if (!this.moving) {
			this.#area = this.stack.scroller();
			this.#before = performance.now();
			this.#frame = requestAnimationFrame(this.#roll);
		}
		const keys = this.moving?.keys ?? this.stack.with(press.key);
		this.moving = { keys, at: this.#dropAt() };
	};

	/** In every frame of a move: near an edge the pages scroll on, the faster the nearer, and the
	 * page lands among those it comes to. */
	#roll = (now: number): void => {
		if (!this.moving) return;
		const since = Math.min(now - this.#before, LONGEST_FRAME);
		this.#before = now;
		this.#frame = requestAnimationFrame(this.#roll);
		const area = this.#area;
		if (!area) return;
		const box = area.getBoundingClientRect();
		const near = (distance: number) => Math.min(Math.max(EDGE - distance, 0), EDGE) / EDGE;
		const speed = near(box.bottom - this.#point.y) - near(this.#point.y - box.top);
		if (speed === 0) return;
		// At least a pixel: less is lost, the browser scrolls whole ones.
		area.scrollTop += Math.sign(speed) * Math.max(1, (Math.abs(speed) * ROLL * since) / 1000);
		const at = this.#dropAt();
		if (at !== this.moving.at) this.moving = { keys: this.moving.keys, at };
	};

	/** Where a page let go now lands: before or after the nearest page. */
	#dropAt(): number {
		const { x, y } = this.#point;
		let best: { index: number; distance: number; after: boolean } | null = null;
		for (const [index, tile] of this.stack.tiles().entries()) {
			const box = tile.getBoundingClientRect();
			const middle = box.left + box.width / 2;
			const distance = Math.hypot(middle - x, box.top + box.height / 2 - y);
			if (!best || distance < best.distance) best = { index, distance, after: x > middle };
		}
		return best ? best.index + (best.after ? 1 : 0) : 0;
	}

	#drop = (): void => {
		const [press, moving] = [this.#press, this.moving];
		if (moving) this.stack.move(moving.keys, moving.at);
		else if (press?.touch && press.armed) this.stack.choose(press.key);
		if (moving || (press?.touch && press.armed)) {
			this.#swallow = true;
			setTimeout(() => (this.#swallow = false), CLICK_AFTER);
		}
		this.release();
	};

	/** Let go without moving anything; also when the editor goes. */
	release = (): void => {
		clearTimeout(this.#timer);
		cancelAnimationFrame(this.#frame);
		this.#press = null;
		this.moving = null;
		window.removeEventListener('pointermove', this.#move);
		window.removeEventListener('pointerup', this.#drop);
		window.removeEventListener('pointercancel', this.release);
	};
}
