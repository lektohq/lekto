// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DOUBLE_MS, isPlainClick, LONG_MS, viewOrOpen } from './view-or-open.ts';

let link: HTMLAnchorElement;
let detach: () => void;
const view = vi.fn();
const open = vi.fn();

/** A click on the link; whether the app kept it. One the app leaves to the link is noted above
 * the link and then stopped. */
function click(detail: number, init: MouseEventInit = {}): { defaultPrevented: boolean } {
	const event = new MouseEvent('click', { bubbles: true, cancelable: true, detail, ...init });
	let kept = false;
	const above = (seen: Event) => {
		kept = seen.defaultPrevented;
		seen.preventDefault();
	};
	document.addEventListener('click', above);
	link.dispatchEvent(event);
	document.removeEventListener('click', above);
	return { defaultPrevented: kept };
}

function pointer(type: string, pointerType: string, x = 10, y = 10) {
	link.dispatchEvent(
		new PointerEvent(type, {
			bubbles: true,
			cancelable: true,
			pointerType,
			isPrimary: true,
			clientX: x,
			clientY: y
		})
	);
}

beforeEach(() => {
	vi.useFakeTimers();
	link = document.createElement('a');
	link.href = '/ui/documents/doc-1';
	document.body.append(link);
	detach = viewOrOpen(view, open)(link) as () => void;
});

afterEach(() => {
	detach();
	link.remove();
	view.mockClear();
	open.mockClear();
});

describe('a link that shows a document first', () => {
	it('shows it on a click, once no second click followed', () => {
		pointer('pointerdown', 'mouse');
		expect(click(1).defaultPrevented).toBe(true);
		expect(view).not.toHaveBeenCalled();
		vi.advanceTimersByTime(DOUBLE_MS);
		expect(view).toHaveBeenCalledOnce();
		expect(open).not.toHaveBeenCalled();
	});

	it('opens it on a double click, without showing it first', () => {
		pointer('pointerdown', 'mouse');
		click(1);
		pointer('pointerdown', 'mouse');
		click(2);
		vi.advanceTimersByTime(DOUBLE_MS);
		expect(open).toHaveBeenCalledOnce();
		expect(view).not.toHaveBeenCalled();
	});

	it('shows it at once on Enter and on a tap', () => {
		click(0);
		expect(view).toHaveBeenCalledOnce();
		pointer('pointerdown', 'touch');
		pointer('pointerup', 'touch');
		click(1);
		expect(view).toHaveBeenCalledTimes(2);
		vi.advanceTimersByTime(LONG_MS);
		expect(open).not.toHaveBeenCalled();
	});

	it('opens it on a long press, and ignores the click its release brings', () => {
		pointer('pointerdown', 'touch');
		const menu = new Event('contextmenu', { cancelable: true });
		link.dispatchEvent(menu);
		expect(menu.defaultPrevented).toBe(true);
		vi.advanceTimersByTime(LONG_MS);
		expect(open).toHaveBeenCalledOnce();
		pointer('pointerup', 'touch');
		click(1);
		expect(view).not.toHaveBeenCalled();
	});

	it('shows it on the next tap where the release of a long press brought no click', () => {
		pointer('pointerdown', 'touch');
		vi.advanceTimersByTime(LONG_MS);
		pointer('pointerup', 'touch');
		expect(view).not.toHaveBeenCalled();
		pointer('pointerdown', 'touch');
		pointer('pointerup', 'touch');
		click(1);
		expect(view).toHaveBeenCalledOnce();
	});

	it('leaves the menu of a mouse to the browser', () => {
		pointer('pointerdown', 'mouse');
		const menu = new Event('contextmenu', { cancelable: true });
		link.dispatchEvent(menu);
		expect(menu.defaultPrevented).toBe(false);
	});

	it('does not open it where the browser takes the finger for itself', () => {
		pointer('pointerdown', 'touch');
		pointer('pointercancel', 'touch');
		vi.advanceTimersByTime(LONG_MS);
		expect(open).not.toHaveBeenCalled();
	});

	it('lets a finger that moves scroll', () => {
		pointer('pointerdown', 'touch');
		pointer('pointermove', 'touch', 10, 40);
		vi.advanceTimersByTime(LONG_MS);
		expect(open).not.toHaveBeenCalled();
	});

	it('leaves a click with a modifier key to the link (a new tab)', () => {
		expect(click(1, { ctrlKey: true }).defaultPrevented).toBe(false);
		expect(click(1, { metaKey: true }).defaultPrevented).toBe(false);
		vi.advanceTimersByTime(DOUBLE_MS);
		expect(view).not.toHaveBeenCalled();
	});
});

describe('a plain click', () => {
	it('is one of the main button without a key, which no one has taken', () => {
		const clicked = (init: MouseEventInit = {}) =>
			new MouseEvent('click', { cancelable: true, ...init });
		expect(isPlainClick(clicked())).toBe(true);
		for (const key of ['metaKey', 'ctrlKey', 'shiftKey', 'altKey'])
			expect(isPlainClick(clicked({ [key]: true })), key).toBe(false);
		expect(isPlainClick(clicked({ button: 1 }))).toBe(false);
		const taken = clicked();
		taken.preventDefault();
		expect(isPlainClick(taken)).toBe(false);
	});
});
