// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it } from 'vitest';
import { isShortcut } from './key-shortcut.ts';

/** A `keydown` of `key` on `target`, as the window hears it. */
function press(target: Element, init: KeyboardEventInit = { key: 'f' }): KeyboardEvent {
	let heard: KeyboardEvent | null = null;
	const hear = (event: Event) => (heard = event as KeyboardEvent);
	window.addEventListener('keydown', hear);
	target.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }));
	window.removeEventListener('keydown', hear);
	return heard!;
}

function html(markup: string): HTMLElement {
	document.body.innerHTML = markup;
	return document.body;
}

afterEach(() => (document.body.innerHTML = ''));

describe('a shortcut of one key (WF-02)', () => {
	it('acts on the page, in either case, without a modifier', () => {
		const body = html('<button>Mehr</button><input aria-label="Suche" />');
		const field = body.querySelector('input');
		const button = body.querySelector('button')!;
		expect(isShortcut(press(button), 'f', field)).toBe(true);
		expect(isShortcut(press(button, { key: 'F' }), 'f', field)).toBe(true);
		expect(isShortcut(press(button, { key: 'f', ctrlKey: true }), 'f', field)).toBe(false);
		expect(isShortcut(press(button, { key: 'g' }), 'f', field)).toBe(false);
		expect(isShortcut(press(body), '/', null)).toBe(false);
		expect(isShortcut(press(body, { key: '/' }), '/', null)).toBe(true);
	});

	it('leaves a key to whoever types or took it, and a keydown without a key', () => {
		const body = html('<input /><textarea></textarea><select></select><button>Mehr</button>');
		for (const tag of ['input', 'textarea', 'select']) {
			expect(isShortcut(press(body.querySelector(tag)!), 'f')).toBe(false);
		}
		const button = body.querySelector('button')!;
		const taken = (event: Event) => event.preventDefault();
		button.addEventListener('keydown', taken);
		expect(isShortcut(press(button), 'f')).toBe(false);
		button.removeEventListener('keydown', taken);
		// A browser's autofill sends a keydown without a key.
		const autofill = press(button, {});
		expect(() => isShortcut(autofill, 'f')).not.toThrow();
		expect(isShortcut(autofill, 'f')).toBe(false);
	});

	it('does not act in an open dialog, list or menu, unless its field stands there too', () => {
		const body = html(`
			<input id="behind" />
			<div role="dialog" aria-modal="true"><button id="done">Fertig</button><input id="inside" /></div>
			<div role="listbox"><div role="option" tabindex="-1" id="option">Bezugszeitraum</div></div>
			<div role="menu"><div role="menuitem" tabindex="-1" id="item">Löschen</div></div>
			<button role="combobox" aria-expanded="true" id="select">Feld</button>
		`);
		const at = (id: string) => body.querySelector(`#${id}`)!;
		// Not from a dialog to a field behind it; to one inside it.
		expect(isShortcut(press(at('done')), 'f', at('behind'))).toBe(false);
		expect(isShortcut(press(at('done')), 'f', at('inside'))).toBe(true);
		// Not in a list or a menu, also not in a `Select`, which keeps the focus.
		expect(isShortcut(press(at('option')), 'f', at('behind'))).toBe(false);
		expect(isShortcut(press(at('item')), 'f', at('behind'))).toBe(false);
		expect(isShortcut(press(at('select')), 'f', at('behind'))).toBe(false);
		// The page's body while a modal dialog is open.
		expect(isShortcut(press(body), 'f', at('behind'))).toBe(false);
	});

	it('acts at a button that opened nothing, though it says it is expanded', () => {
		const body = html('<button aria-expanded="true">Filter einklappen</button>');
		expect(isShortcut(press(body.querySelector('button')!), 'f')).toBe(true);
	});
});
