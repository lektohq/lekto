import { CompletionContext } from '@codemirror/autocomplete';
import { EditorState } from '@codemirror/state';
import { describe, expect, it, vi } from 'vitest';
import { pressOnKey } from '#lib/key-shortcut.ts';
import { SHORTCUTS } from '#lib/shortcuts.ts';

// The real editor here, not the text area the other tests get.
vi.unmock('#lib/templates/codemirror.ts');
const { completionSource, mountTemplateEditor } = await import('./codemirror.ts');
const { filtersFor } = await import('./liquid.ts');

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

function complete(text: string) {
	const state = EditorState.create({ doc: text });
	return completionSource(lists)(new CompletionContext(state, text.length, false));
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
		expect(complete('{% ')?.options.map((option) => option.label)).toContain('if');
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

describe('editor', () => {
	it('cuts what is pasted to the room left, as a field with a maxlength does', () => {
		const parent = document.createElement('div');
		document.body.append(parent);
		const changes: string[] = [];
		const editor = mountTemplateEditor({
			parent,
			value: 'Lohn ',
			onchange: (value) => changes.push(value),
			completions: lists,
			id: 'short',
			label: 'Short',
			maxlength: 10
		});
		editor.edit((text) => ({ text: `${text}{{ contact }}`, cursor: 18 }));
		expect(changes.at(-1)).toBe('Lohn {{ co');
		editor.destroy();
	});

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

	it('colours the template and edits at the selection', () => {
		const parent = document.createElement('div');
		document.body.append(parent);
		const changes: string[] = [];
		const editor = mountTemplateEditor({
			parent,
			value: '{{ contact }}',
			onchange: (value) => changes.push(value),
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
		editor.setValue('Lohn ');
		editor.edit((text) => ({ text: `${text}{{ pages }}`, cursor: 16 }));
		expect(changes.at(-1)).toBe('Lohn {{ pages }}');
		editor.setInvalid(true, 'unknown value field.x');
		const field = root?.querySelector('[aria-invalid="true"]');
		expect(field?.getAttribute('aria-description')).toBe('unknown value field.x');
		// Focus inside the editor is not taken for focus that left a dialog's trap.
		const seen: EventTarget[] = [];
		const trap = (event: Event) => seen.push(event.composedPath()[0]);
		document.addEventListener('focusin', trap, { capture: true });
		editor.focus();
		document.removeEventListener('focusin', trap, { capture: true });
		expect(root?.activeElement?.classList.contains('cm-content')).toBe(true);
		expect(seen).toEqual([]);
		editor.destroy();
		expect(parent.childElementCount).toBe(0);
		parent.remove();
	});
});
