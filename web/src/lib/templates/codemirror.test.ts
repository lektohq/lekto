import {
	CompletionContext,
	insertCompletionText,
	pickedCompletion
} from '@codemirror/autocomplete';
import { EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { pressOnKey } from '#lib/key-shortcut.ts';
import { SHORTCUTS } from '#lib/shortcuts.ts';

// The real editor here, not the text area the other tests get; the contract below runs on both.
vi.unmock('#lib/templates/codemirror.ts');
const { completionSource, mountTemplateEditor } = await import('./codemirror.ts');
const { filtersFor } = await import('./liquid.ts');
const fake = await import('#lib/testing/fake-template-editor.ts');

const lists = () => ({
	names: [
		{ name: 'title', label: 'Title' },
		{ name: 'contact', label: 'Contact' },
		{ name: 'steps.flow', label: 'Answer of flow' },
		{ name: 'facts.invoice_number', label: 'Invoice number' },
		{ name: 'facts.girocode.iban', label: 'IBAN of the GiroCode' }
	],
	fields: [{ key: 'la_brutto', name: 'LA_Brutto' }]
});

function complete(text: string, at = text.length) {
	const state = EditorState.create({ doc: text });
	return completionSource(lists)(new CompletionContext(state, at, false));
}

describe('completion', () => {
	it('offers values and fields after {{ and closes the braces', () => {
		const result = complete('Lohn {{ ');
		expect(result?.from).toBe(8);
		expect(result?.options.map((option) => [option.label, option.apply])).toEqual([
			['title', 'title }}'],
			['contact', 'contact }}'],
			['steps.flow', 'steps.flow }}'],
			['facts.invoice_number', 'facts.invoice_number }}'],
			['facts.girocode.iban', 'facts.girocode.iban }}'],
			['field.la_brutto', 'field.la_brutto }}']
		]);
		// Listed as given, not by the alphabet.
		const boosts = result?.options.map((option) => option.boost ?? 0) ?? [];
		expect([...boosts].sort((a, b) => b - a)).toEqual(boosts);
		// The braces that stand after the cursor stay the only ones.
		expect(complete('{{ con }}', 6)?.options[1].apply).toBe('contact');
	});

	it('offers field keys after field., filters after | and tags after {%', () => {
		expect(complete('{{ field.la }}'.slice(0, 11))?.options.map((option) => option.label)).toEqual([
			'la_brutto'
		]);
		const filters = complete('{{ contact | ');
		expect(filters?.options.find((option) => option.label === 'date')?.apply).toBe("date: '%Y-%m'");
		// `json` is for the body of a webhook: only where the editor says so.
		expect(filters?.options.map((option) => option.label)).not.toContain('json');
		const state = EditorState.create({ doc: '{{ title | ' });
		const body = completionSource(() => ({ ...lists(), filters: filtersFor('webhook') }))(
			new CompletionContext(state, 11, false)
		);
		expect(body?.options.map((option) => option.label)).toContain('json');
		const tags = complete('{% ')?.options.map((option) => [option.label, option.apply]);
		expect(tags).toContainEqual(['if', 'if ']);
		expect(complete('Lohn ')).toBeNull();
	});

	it('offers the next part of a path after facts.', () => {
		const parts = (text: string) =>
			complete(text)?.options.map((option) => [option.label, option.apply]);
		expect(parts('{{ facts.')).toEqual([
			['invoice_number', 'invoice_number }}'],
			['girocode', 'girocode.']
		]);
		expect(parts('{{ facts.girocode.ib')).toEqual([['iban', 'iban }}']]);
	});

	it('offers the day reached after trigger. when the rule has the trigger date', () => {
		const state = EditorState.create({ doc: '{{ trigger.' });
		const dated = completionSource(() => ({
			...lists(),
			names: [...lists().names, { name: 'trigger.day', label: 'Date: day' }]
		}))(new CompletionContext(state, 11, false));
		expect(dated?.options.map((option) => [option.label, option.apply])).toEqual([
			['day', 'day }}']
		]);
		expect(complete('{{ trigger.')?.options ?? []).toEqual([]);
	});

	it('offers the steps before that ask after steps.', () => {
		expect(complete('{{ steps.')?.options.map((option) => [option.label, option.apply])).toEqual([
			['flow', 'flow }}']
		]);
	});
});

// What a component sees of an editor, the same for CodeMirror and the text area the component
// tests get: each mounts it, finds the element that holds the text and its attributes, and pastes
// into it.
const EDITORS = [
	{
		name: 'CodeMirror',
		mount: mountTemplateEditor,
		field: (parent: HTMLElement, id: string) =>
			parent.querySelector(`#${id}`)?.shadowRoot?.querySelector('.cm-content') ?? null,
		// userEvent does not reach into a shadow root.
		paste: async (field: Element, text: string) => {
			const event = new Event('paste', { bubbles: true, cancelable: true });
			field.dispatchEvent(Object.assign(event, { clipboardData: { getData: () => text } }));
		}
	},
	{
		name: 'the text area of the component tests',
		mount: fake.mountTemplateEditor,
		field: (parent: HTMLElement, id: string) => parent.querySelector(`textarea#${id}`),
		paste: (_: Element, text: string) => userEvent.paste(text)
	}
];

describe.each(EDITORS)("the editor's contract: $name", ({ mount, field, paste }) => {
	function mounted(
		value: string,
		room: number,
		more: { invalid?: boolean; reason?: string; autofocus?: boolean } = {}
	) {
		const parent = document.createElement('div');
		document.body.append(parent);
		const changes: string[] = [];
		const onfull = vi.fn();
		const editor = mount({
			parent,
			value,
			onchange: (text) => changes.push(text),
			onfull,
			completions: lists,
			id: 'title',
			label: 'Title',
			maxlength: room,
			...more
		});
		return { parent, editor, changes, onfull, field: () => field(parent, 'title') };
	}

	/** Puts `text` at the selection, the cursor after it, as the buttons that insert a value do. */
	const insert = (text: string) => (_: string, from: number, to: number) => ({
		from,
		to,
		insert: text,
		cursor: from + text.length
	});
	/** Only puts the cursor there. */
	const at = (cursor: number) => ({ from: cursor, to: cursor, insert: '', cursor });

	it('reports no text it starts with, a text set from outside, the same one not', () => {
		const { parent, editor, changes, field } = mounted('Lohn', 500);
		expect(field()?.getAttribute('aria-label')).toBe('Title');
		expect(changes).toEqual([]);
		editor.setValue('Gehalt');
		expect(changes).toEqual(['Gehalt']);
		editor.setValue('Gehalt');
		expect(changes).toEqual(['Gehalt']);
		editor.destroy();
		parent.remove();
	});

	it('edits at the selection, the cursor where the change puts it, and reports the text', () => {
		const { parent, editor, changes } = mounted('Lohn Gehalt', 500);
		editor.edit(() => at(5));
		editor.edit(insert('{{ pages }}'));
		editor.edit(insert(' '));
		expect(changes.at(-1)).toBe('Lohn {{ pages }} Gehalt');
		editor.destroy();
		parent.remove();
	});

	it('starts with the cursor at the start, at the end when it takes the focus', () => {
		const still = mounted('Lohn', 500);
		still.editor.edit(insert('|'));
		expect(still.changes).toEqual(['|Lohn']);
		still.editor.destroy();
		still.parent.remove();
		const focused = mounted('Lohn', 500, { autofocus: true });
		focused.editor.edit(insert('|'));
		expect(focused.changes).toEqual(['Lohn|']);
		focused.editor.destroy();
		focused.parent.remove();
	});

	it('keeps the cursor at the end of a text set from outside if it stood at the end, else puts it at the start', () => {
		const { parent, editor, changes } = mounted('Lohn', 500);
		editor.edit(() => at(2));
		editor.setValue('Gehalt');
		editor.edit(insert('|'));
		expect(changes.at(-1)).toBe('|Gehalt');
		editor.edit((text) => at(text.length));
		editor.setValue('Lohn und Gehalt');
		editor.edit(insert('|'));
		expect(changes.at(-1)).toBe('Lohn und Gehalt|');
		editor.destroy();
		parent.remove();
	});

	it('cuts what is pasted to the room left, as a field with a maxlength does', async () => {
		const { parent, editor, changes, onfull, field } = mounted('Lohn ', 10, { autofocus: true });
		await paste(field()!, '{{ contact }}');
		expect(changes).toEqual(['Lohn {{ co']);
		expect(onfull).not.toHaveBeenCalled();
		editor.destroy();
		parent.remove();
	});

	it('puts in what is inserted whole, or leaves it out and says so', () => {
		const { parent, editor, changes, onfull } = mounted('{{ title }}', 16);
		editor.edit(insert('Lohn '));
		expect(changes).toEqual(['Lohn {{ title }}']);
		expect(onfull).not.toHaveBeenCalled();
		editor.edit(insert('{{ contact }}'));
		expect(changes).toEqual(['Lohn {{ title }}']);
		expect(onfull).toHaveBeenCalledOnce();
		// The cursor is where it was, with the text to replace.
		editor.edit(insert('|'));
		editor.edit((text) => ({ ...at(0), to: text.length }));
		expect(changes.at(-1)).toBe('');
		editor.edit(insert('{{ contact }}'));
		expect(changes.at(-1)).toBe('{{ contact }}');
		editor.destroy();
		parent.remove();
	});

	it('counts characters as the API does, an emoji as one', () => {
		const { parent, editor, changes, onfull } = mounted('', 10);
		editor.setValue('😀'.repeat(12));
		expect(changes).toEqual(['😀'.repeat(10)]);
		editor.edit(() => ({ ...at(0), to: '😀'.length }));
		editor.edit(insert('x'));
		expect(changes.at(-1)).toBe(`x${'😀'.repeat(9)}`);
		expect(onfull).not.toHaveBeenCalled();
		editor.edit(insert('y'));
		expect(onfull).toHaveBeenCalledOnce();
		editor.destroy();
		parent.remove();
	});

	it('takes whatever makes a text shorter, also one over the limit', () => {
		const { parent, editor, changes, onfull } = mounted('Lohn {{ title }}', 10);
		editor.edit(() => ({ ...at(0), to: 'Lohn '.length }));
		expect(changes).toEqual(['{{ title }}']);
		expect(onfull).not.toHaveBeenCalled();
		editor.destroy();
		parent.remove();
	});

	it('cuts a text set from outside to the room, the cursor after what it kept', () => {
		const { parent, editor, changes } = mounted('Lohn', 10);
		editor.setValue('Lohn {{ contact }}');
		expect(changes).toEqual(['Lohn {{ co']);
		editor.setValue('Gehalt');
		editor.edit(() => at(3));
		editor.setValue('Lohn {{ contact }}');
		let cursor = -1;
		editor.edit((_, from) => at((cursor = from)));
		expect(cursor).toBe(10);
		editor.destroy();
		parent.remove();
	});

	it('marks the field invalid with its reason, and clears both', () => {
		const { parent, editor, field } = mounted('{{ field.x }}', 500, {
			invalid: true,
			reason: 'unknown value field.x'
		});
		expect(field()?.getAttribute('aria-invalid')).toBe('true');
		expect(field()?.getAttribute('aria-description')).toBe('unknown value field.x');
		editor.setInvalid(false);
		expect(field()?.hasAttribute('aria-invalid')).toBe(false);
		expect(field()?.hasAttribute('aria-description')).toBe(false);
		editor.setInvalid(true, 'unknown value field.y');
		expect(field()?.getAttribute('aria-invalid')).toBe('true');
		expect(field()?.getAttribute('aria-description')).toBe('unknown value field.y');
		editor.destroy();
		parent.remove();
	});

	it('leaves nothing in its parent once destroyed', () => {
		const { parent, editor, field } = mounted('Lohn', 500);
		expect(field()).not.toBeNull();
		editor.destroy();
		expect(parent.childElementCount).toBe(0);
		parent.remove();
	});
});

describe('editor', () => {
	it("leaves ⌘↵ to the form's main action; Enter starts a new line", () => {
		const form = document.createElement('form');
		const parent = document.createElement('div');
		const save = document.createElement('button');
		save.type = 'button';
		const pressed = vi.fn();
		save.addEventListener('click', pressed);
		form.append(parent, save);
		document.body.append(form);
		const press = pressOnKey(SHORTCUTS.dialogSubmit, () => save);
		window.addEventListener('keydown', press);
		// jsdom measures no text: where the cursor stands after a new line is nowhere.
		Object.assign(Range.prototype, {
			getClientRects: () => [],
			getBoundingClientRect: () => new DOMRect()
		});
		const changes: string[] = [];
		const editor = mountTemplateEditor({
			parent,
			value: 'Lohn',
			onchange: (value) => changes.push(value),
			onfull: () => {},
			completions: lists,
			id: 'body',
			label: 'Body',
			maxlength: 500,
			autofocus: true
		});
		const content = parent.querySelector('#body')?.shadowRoot?.querySelector('.cm-content');
		const enter = (init: KeyboardEventInit = {}) =>
			content?.dispatchEvent(
				new KeyboardEvent('keydown', {
					key: 'Enter',
					bubbles: true,
					composed: true,
					cancelable: true,
					...init
				})
			);
		enter({ ctrlKey: true });
		expect(changes).toEqual([]);
		expect(pressed).toHaveBeenCalledOnce();
		enter();
		expect(changes).toEqual(['Lohn\n']);
		expect(pressed).toHaveBeenCalledOnce();
		window.removeEventListener('keydown', press);
		editor.destroy();
		form.remove();
		Reflect.deleteProperty(Range.prototype, 'getClientRects');
		Reflect.deleteProperty(Range.prototype, 'getBoundingClientRect');
	});

	it('puts in a completion whole, or leaves it out and says so', () => {
		const parent = document.createElement('div');
		document.body.append(parent);
		const changes: string[] = [];
		const onfull = vi.fn();
		const editor = mountTemplateEditor({
			parent,
			value: '{{ ',
			onchange: (value) => changes.push(value),
			onfull,
			completions: lists,
			id: 'title',
			label: 'Title',
			maxlength: 12
		});
		const inside = parent.querySelector('#title')?.shadowRoot?.querySelector('.cm-editor');
		const view = EditorView.findFromDOM(inside as HTMLElement)!;
		// Picked from the list, whose place jsdom cannot measure.
		const pick = (label: string) =>
			view.dispatch({
				...insertCompletionText(view.state, `${label} }}`, 3, view.state.doc.length),
				annotations: pickedCompletion.of({ label })
			});
		pick('contact');
		expect(changes).toEqual([]);
		expect(onfull).toHaveBeenCalledOnce();
		pick('title');
		expect(changes).toEqual(['{{ title }}']);
		expect(onfull).toHaveBeenCalledOnce();
		editor.destroy();
		parent.remove();
	});

	it('colours the template in a shadow root and keeps focus inside it', () => {
		const parent = document.createElement('div');
		document.body.append(parent);
		const editor = mountTemplateEditor({
			parent,
			value: '{{ contact }}',
			onchange: () => {},
			onfull: () => {},
			completions: lists,
			id: 'title',
			label: 'Title',
			maxlength: 500
		});
		// In a shadow root, where CodeMirror's styles are a constructed sheet, not a <style>.
		const root = parent.querySelector('#title')?.shadowRoot;
		expect(root?.querySelector('.tpl-variable')?.textContent).toBe('contact');
		expect(root?.querySelector('[aria-label="Title"]')).not.toBeNull();
		expect(document.head.querySelector('style')).toBeNull();
		// Focus inside the editor is not taken for focus that left a dialog's trap.
		const seen: EventTarget[] = [];
		const trap = (event: Event) => seen.push(event.composedPath()[0]);
		document.addEventListener('focusin', trap, { capture: true });
		editor.focus();
		document.removeEventListener('focusin', trap, { capture: true });
		expect(root?.activeElement?.classList.contains('cm-content')).toBe(true);
		expect(seen).toEqual([]);
		editor.destroy();
		parent.remove();
	});
});
