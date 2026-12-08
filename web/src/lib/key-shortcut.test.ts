// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { session } from '#lib/session.svelte.ts';
import { SHORTCUTS } from '#lib/shortcuts.ts';
import { deviceOf } from '#lib/testing/browser.ts';
import { isNamedShortcut, isShortcut, pressOnKey } from './key-shortcut.ts';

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

afterEach(() => {
	document.body.innerHTML = '';
	session.clear();
});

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

	it('leaves a key to a field in a shadow root, as the template editor has it', () => {
		const host = html('<div id="editor"></div>').querySelector('#editor')!;
		const root = host.attachShadow({ mode: 'open' });
		root.innerHTML = '<div contenteditable="true"></div><button>Hilfe</button>';
		// The window hears both keys from the host; the editable text keeps its own.
		const acted: boolean[] = [];
		const hear = (event: Event) => acted.push(isShortcut(event as KeyboardEvent, 'u'));
		window.addEventListener('keydown', hear);
		for (const target of [root.querySelector('div')!, root.querySelector('button')!]) {
			target.dispatchEvent(
				new KeyboardEvent('keydown', { key: 'u', bubbles: true, composed: true, cancelable: true })
			);
		}
		window.removeEventListener('keydown', hear);
		expect(acted).toEqual([false, true]);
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

	it('acts for a character typed with AltGr, not with Ctrl, Alt or ⌘ alone', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		const button = html('<button>Mehr</button>').querySelector('button')!;
		// `#` on a French keyboard is AltGr+3, which Windows reports as Ctrl and Alt.
		const hash = { key: '#', code: 'Digit3' };
		expect(isShortcut(press(button, { ...hash, ctrlKey: true, altKey: true }), '#')).toBe(true);
		expect(isShortcut(press(button, { ...hash, modifierAltGraph: true }), '#')).toBe(true);
		expect(isShortcut(press(button, { ...hash, ctrlKey: true }), '#')).toBe(false);
		expect(isShortcut(press(button, { ...hash, altKey: true }), '#')).toBe(false);
		expect(
			isShortcut(press(button, { ...hash, ctrlKey: true, altKey: true, metaKey: true }), '#')
		).toBe(false);
		// The ⌥ of an Apple device is no AltGr.
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		expect(isShortcut(press(button, { ...hash, ctrlKey: true, altKey: true }), '#')).toBe(false);
	});

	it('acts once while its key is held, J and K again and again', () => {
		const button = html('<button>Mehr</button>').querySelector('button')!;
		expect(isShortcut(press(button, { key: 'x', repeat: true }), 'x')).toBe(false);
		expect(isShortcut(press(button, { key: '?', repeat: true }), '?')).toBe(false);
		expect(isShortcut(press(button, { key: 'j', repeat: true }), 'j')).toBe(true);
		expect(isShortcut(press(button, { key: 'k', repeat: true }), 'k')).toBe(true);
	});

	it('acts at a button that opened nothing, though it says it is expanded', () => {
		const body = html('<button aria-expanded="true">Filter einklappen</button>');
		expect(isShortcut(press(body.querySelector('button')!), 'f')).toBe(true);
	});
});

describe('the switch of the shortcuts of one key', () => {
	it('turns them off, not Esc nor ⌘↵', () => {
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		const body = html('<button>Mehr</button>');
		const button = body.querySelector('button')!;
		session.characterKeys = false;
		expect(isShortcut(press(button), 'f')).toBe(false);
		expect(isNamedShortcut(press(button, { key: 'Escape' }), 'escape')).toBe(true);
		expect(isNamedShortcut(press(button, { key: 'Enter', metaKey: true }), 'mod+enter')).toBe(true);
	});

	it('lets a key act on a box one does not type into', () => {
		const body = html('<input type="checkbox" /><input type="text" />');
		expect(isShortcut(press(body.querySelector('[type="checkbox"]')!, { key: 'x' }), 'x')).toBe(
			true
		);
		expect(isShortcut(press(body.querySelector('[type="text"]')!, { key: 'x' }), 'x')).toBe(false);
	});
});

describe('⌘↵ (Ctrl+Enter)', () => {
	it('presses the button from a field of its layer, never a held one', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		const body = html(`
			<div role="dialog" aria-modal="true">
				<input id="name" /><button id="save" type="submit">Speichern</button>
			</div>`);
		const save = body.querySelector<HTMLButtonElement>('#save')!;
		const clicked = vi.fn();
		save.addEventListener('click', clicked);
		const keydown = pressOnKey(SHORTCUTS.dialogSubmit, () => save);
		const field = body.querySelector('#name')!;
		keydown(press(field, { key: 'Enter', ctrlKey: true }));
		expect(clicked).toHaveBeenCalledOnce();
		keydown(press(field, { key: 'Enter' }));
		keydown(press(field, { key: 'Enter', metaKey: true }));
		save.disabled = true;
		keydown(press(field, { key: 'Enter', ctrlKey: true }));
		expect(clicked).toHaveBeenCalledOnce();
	});

	it('leaves the page alone while a dialog lies over it', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		const body = html(`
			<form><input id="title" /><button id="confirm" type="submit">Bestätigen</button></form>
			<div role="dialog" aria-modal="true"><input id="name" /></div>`);
		const confirm = body.querySelector<HTMLButtonElement>('#confirm')!;
		const clicked = vi.fn((event: Event) => event.preventDefault());
		confirm.addEventListener('click', clicked);
		const keydown = pressOnKey(SHORTCUTS.documentConfirm, () => confirm);
		keydown(press(body.querySelector('#name')!, { key: 'Enter', ctrlKey: true }));
		expect(clicked).not.toHaveBeenCalled();
	});

	it('presses once while the keys are held', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		// Held past the moment a question opens, it would press the question's button too.
		const body = html(`
			<div role="dialog" aria-modal="true">
				<input id="name" /><button id="save" type="submit">Speichern</button>
			</div>`);
		const save = body.querySelector<HTMLButtonElement>('#save')!;
		const clicked = vi.fn();
		save.addEventListener('click', clicked);
		const keydown = pressOnKey(SHORTCUTS.dialogSubmit, () => save);
		const field = body.querySelector('#name')!;
		keydown(press(field, { key: 'Enter', ctrlKey: true }));
		keydown(press(field, { key: 'Enter', ctrlKey: true, repeat: true }));
		expect(clicked).toHaveBeenCalledOnce();
	});

	it('presses the button of its own form, not from a field of another one', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		// The header's search, a form of its own, and the document's form.
		const body = html(`
			<form role="search"><input id="words" aria-label="Suche" /></form>
			<form><input id="title" /><button id="confirm" type="submit">Bestätigen</button></form>
			<a id="back" href="/ui/documents">Zurück</a>`);
		const confirm = body.querySelector<HTMLButtonElement>('#confirm')!;
		const clicked = vi.fn((event: Event) => event.preventDefault());
		confirm.addEventListener('click', clicked);
		const keydown = pressOnKey(SHORTCUTS.documentConfirm, () => confirm);
		const ctrlEnter = { key: 'Enter', ctrlKey: true };
		keydown(press(body.querySelector('#words')!, ctrlEnter));
		expect(clicked).not.toHaveBeenCalled();
		// From its own field, and from outside any form.
		keydown(press(body.querySelector('#title')!, ctrlEnter));
		keydown(press(body.querySelector('#back')!, ctrlEnter));
		expect(clicked).toHaveBeenCalledTimes(2);
	});
});
