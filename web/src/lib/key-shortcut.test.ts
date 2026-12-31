// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { session } from '#lib/session.svelte.ts';
import { SHORTCUTS, type Shortcut } from '#lib/shortcuts.ts';
import { deviceOf } from '#lib/testing/browser.ts';
import { isNamedShortcut, isShortcut, pressOnKey, shortcutWay } from './key-shortcut.ts';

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

describe('a shortcut of one key', () => {
	it('acts on the page, in either case, without a modifier', () => {
		const body = html('<button>Mehr</button><input aria-label="Suche" />');
		const field = body.querySelector('input');
		const button = body.querySelector('button')!;
		expect(isShortcut(press(button), SHORTCUTS.filters, field)).toBe(true);
		expect(isShortcut(press(button, { key: 'F' }), SHORTCUTS.filters, field)).toBe(true);
		expect(isShortcut(press(button, { key: 'f', ctrlKey: true }), SHORTCUTS.filters, field)).toBe(
			false
		);
		expect(isShortcut(press(button, { key: 'g' }), SHORTCUTS.filters, field)).toBe(false);
		expect(isShortcut(press(body), SHORTCUTS.search, null)).toBe(false);
		expect(isShortcut(press(body, { key: '/' }), SHORTCUTS.search, null)).toBe(true);
	});

	it('leaves a key to whoever types or took it, and a keydown without a key', () => {
		const body = html(
			'<input /><textarea></textarea><select></select><p contenteditable="plaintext-only"></p><button>Mehr</button>'
		);
		for (const tag of ['input', 'textarea', 'select', 'p']) {
			expect(isShortcut(press(body.querySelector(tag)!), SHORTCUTS.filters), tag).toBe(false);
		}
		const button = body.querySelector('button')!;
		const taken = (event: Event) => event.preventDefault();
		button.addEventListener('keydown', taken);
		expect(isShortcut(press(button), SHORTCUTS.filters)).toBe(false);
		button.removeEventListener('keydown', taken);
		// A browser's autofill sends a keydown without a key.
		const autofill = press(button, {});
		expect(() => isShortcut(autofill, SHORTCUTS.filters)).not.toThrow();
		expect(isShortcut(autofill, SHORTCUTS.filters)).toBe(false);
	});

	it('leaves a key to a field in a shadow root, as the template editor has it', () => {
		const host = html('<div id="editor"></div>').querySelector('#editor')!;
		const root = host.attachShadow({ mode: 'open' });
		root.innerHTML = '<div contenteditable="true"></div><button>Hilfe</button>';
		// The window hears both keys from the host; the editable text keeps its own.
		const acted: boolean[] = [];
		const hear = (event: Event) => acted.push(isShortcut(event as KeyboardEvent, SHORTCUTS.upload));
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
		/** Whether F, pressed at `#at` beside nothing but `layer`, reaches the field `#to`. */
		const reaches = (layer: string, to = 'behind') => {
			const body = html(`<input id="behind" />${layer}`);
			const at = body.querySelector('#at') ?? body;
			return isShortcut(press(at), SHORTCUTS.filters, body.querySelector(`#${to}`));
		};
		const dialog = (button: string) =>
			`<div role="dialog" aria-modal="true"><button ${button}>Fertig</button><input id="inside" /></div>`;
		// Not from a dialog to a field behind it; to one inside it.
		expect(reaches(dialog('id="at"'))).toBe(false);
		expect(reaches(dialog('id="at"'), 'inside')).toBe(true);
		// Not in a list or a menu, also not in a `Select`, which keeps the focus.
		const option = '<div role="option" tabindex="-1" id="at">Bezugszeitraum</div>';
		expect(reaches(`<div role="listbox">${option}</div>`)).toBe(false);
		const item = '<div role="menuitem" tabindex="-1" id="at">Löschen</div>';
		expect(reaches(`<div role="menu">${item}</div>`)).toBe(false);
		expect(reaches('<button role="combobox" aria-expanded="true" id="at">Feld</button>')).toBe(
			false
		);
		// Nor at the button of an open menu.
		expect(reaches('<button aria-haspopup="menu" aria-expanded="true" id="at">Mehr</button>')).toBe(
			false
		);
		// The page's body while a modal dialog is open.
		expect(reaches(dialog(''))).toBe(false);
		expect(reaches('')).toBe(true);
	});

	it('acts on every key of a shortcut, not only on its first', () => {
		const button = html('<button>Mehr</button>').querySelector('button')!;
		expect(shortcutWay(press(button, { key: '1' }), SHORTCUTS.inboxTabs)).toBe(0);
		expect(shortcutWay(press(button, { key: '6' }), SHORTCUTS.inboxTabs)).toBe(5);
		expect(shortcutWay(press(button, { key: '7' }), SHORTCUTS.inboxTabs)).toBe(-1);
		const two: Shortcut = { keys: [['n'], ['b']], area: 'lists', label: () => 'Weiter' };
		expect(isShortcut(press(button, { key: 'b' }), two)).toBe(true);
	});

	it('acts for a character typed with AltGr, not with Ctrl, Alt or ⌘ alone', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		const button = html('<button>Mehr</button>').querySelector('button')!;
		// `#` on a French keyboard is AltGr+3, which Windows reports as Ctrl and Alt.
		const hash = { key: '#', code: 'Digit3' };
		expect(
			isShortcut(press(button, { ...hash, ctrlKey: true, altKey: true }), SHORTCUTS.documentDelete)
		).toBe(true);
		// Other systems tell AltGr by its name, beside Alt or alone.
		for (const altKey of [false, true])
			expect(
				isShortcut(
					press(button, { ...hash, altKey, modifierAltGraph: true }),
					SHORTCUTS.documentDelete
				)
			).toBe(true);
		expect(isShortcut(press(button, { ...hash, ctrlKey: true }), SHORTCUTS.documentDelete)).toBe(
			false
		);
		expect(isShortcut(press(button, { ...hash, altKey: true }), SHORTCUTS.documentDelete)).toBe(
			false
		);
		expect(
			isShortcut(
				press(button, { ...hash, ctrlKey: true, altKey: true, metaKey: true }),
				SHORTCUTS.documentDelete
			)
		).toBe(false);
		// The ⌥ of an Apple device is no AltGr.
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		expect(
			isShortcut(press(button, { ...hash, ctrlKey: true, altKey: true }), SHORTCUTS.documentDelete)
		).toBe(false);
	});

	it('acts for a character typed with ⌥ on an Apple device, not with ⌘ or Ctrl beside it', () => {
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		const button = html('<button>Mehr</button>').querySelector('button')!;
		// `#` on a British keyboard of a Mac is ⌥3.
		const hash = { key: '#', code: 'Digit3', altKey: true };
		expect(isShortcut(press(button, hash), SHORTCUTS.documentDelete)).toBe(true);
		expect(isShortcut(press(button, { ...hash, metaKey: true }), SHORTCUTS.documentDelete)).toBe(
			false
		);
		expect(isShortcut(press(button, { ...hash, ctrlKey: true }), SHORTCUTS.documentDelete)).toBe(
			false
		);
		// What ⌥ makes of a letter is another character (⌥J is ∆): no J.
		expect(isShortcut(press(button, { key: '∆', altKey: true }), SHORTCUTS.listNext)).toBe(false);
		// Elsewhere Alt alone types no character.
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		expect(isShortcut(press(button, hash), SHORTCUTS.documentDelete)).toBe(false);
	});

	it('acts once while its key is held, J and K again and again', () => {
		const button = html('<button>Mehr</button>').querySelector('button')!;
		expect(isShortcut(press(button, { key: 'x', repeat: true }), SHORTCUTS.listChoose)).toBe(false);
		expect(isShortcut(press(button, { key: '?', repeat: true }), SHORTCUTS.help)).toBe(false);
		for (const next of [SHORTCUTS.listNext, SHORTCUTS.documentNext])
			expect(isShortcut(press(button, { key: 'j', repeat: true }), next)).toBe(true);
		for (const previous of [SHORTCUTS.listPrevious, SHORTCUTS.documentPrevious])
			expect(isShortcut(press(button, { key: 'k', repeat: true }), previous)).toBe(true);
	});

	it('acts at a button that opened nothing, though it says it is expanded', () => {
		const body = html('<button aria-expanded="true">Filter einklappen</button>');
		expect(isShortcut(press(body.querySelector('button')!), SHORTCUTS.filters)).toBe(true);
	});
});

describe('the switch of the shortcuts of one key', () => {
	it('turns them off, not Esc nor ⌘↵', () => {
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		const body = html('<button>Mehr</button>');
		const button = body.querySelector('button')!;
		session.characterKeys = false;
		expect(isShortcut(press(button), SHORTCUTS.filters)).toBe(false);
		expect(isNamedShortcut(press(button, { key: 'Escape' }), SHORTCUTS.dialogClose)).toBe(true);
		expect(
			isNamedShortcut(press(button, { key: 'Enter', metaKey: true }), SHORTCUTS.dialogSubmit)
		).toBe(true);
	});

	it('lets a key act on a box one does not type into', () => {
		const body = html('<input type="checkbox" /><input type="radio" /><input type="text" />');
		for (const box of ['checkbox', 'radio'])
			expect(
				isShortcut(
					press(body.querySelector(`[type="${box}"]`)!, { key: 'x' }),
					SHORTCUTS.listChoose
				),
				box
			).toBe(true);
		expect(
			isShortcut(press(body.querySelector('[type="text"]')!, { key: 'x' }), SHORTCUTS.listChoose)
		).toBe(false);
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

	it('leaves a dialog alone while a question lies over it', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		const body = html(`
			<div role="dialog" aria-modal="true"><button id="save">Speichern</button></div>
			<div role="alertdialog" aria-modal="true"><button id="discard">Verwerfen</button></div>`);
		const [save, discard] = body.querySelectorAll('button');
		const clicked: string[] = [];
		for (const button of [save, discard])
			button.addEventListener('click', () => clicked.push(button.id));
		const ctrlEnter = press(discard, { key: 'Enter', ctrlKey: true });
		pressOnKey(SHORTCUTS.dialogSubmit, () => save)(ctrlEnter);
		pressOnKey(SHORTCUTS.dialogSubmit, () => discard)(ctrlEnter);
		expect(clicked).toEqual(['discard']);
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
