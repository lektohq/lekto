/**
 * The template editor for tests: a plain text area in place of CodeMirror. Same options, handle
 * and behaviour as `#lib/templates/codemirror.ts` (`codemirror.test.ts` runs one set of cases on
 * both); `tests/setup.ts` puts it in.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
 */
import { characters } from '#lib/characters.ts';
import type { EditorHandle, EditorOptions } from '#lib/templates/codemirror.ts';

const completions = new WeakMap<HTMLTextAreaElement, EditorOptions['completions']>();

/** The names (`trigger.day`, `title`) the editor in `area` offers to complete. */
export function namesOffered(area: HTMLElement): string[] {
	const lists = area instanceof HTMLTextAreaElement ? completions.get(area) : undefined;
	return lists ? lists().names.map((entry) => entry.name) : [];
}

export function mountTemplateEditor(options: EditorOptions): EditorHandle {
	const area = document.createElement('textarea');
	completions.set(area, options.completions);
	area.value = options.value;
	if (options.id) area.id = options.id;
	if (options.label) area.setAttribute('aria-label', options.label);
	if (options.invalid) area.setAttribute('aria-invalid', 'true');
	if (options.reason) area.setAttribute('aria-description', options.reason);
	area.maxLength = options.maxlength;
	area.addEventListener('input', () => options.onchange(area.value));
	options.parent.append(area);
	// The cursor starts at the start of the text, at its end when the editor takes the focus.
	const start = options.autofocus ? area.value.length : 0;
	area.setSelectionRange(start, start);
	if (options.autofocus) area.focus();
	// The characters a text may have (`withinLength`).
	const room = () => Math.max(options.maxlength, characters(area.value).length);
	// A text set from outside replaces the whole text, as the real editor's does. What does not fit
	// is cut from its end, the cursor then after what is kept (`withinLength`); else the cursor
	// goes where CodeMirror maps it (`ChangeDesc.mapPos`): the end of the old text to the end of
	// the new, any other place to the start; a selection's start not at the start goes to the end
	// (where that would put it after the selection's end, which CodeMirror keeps, the text area
	// keeps an empty one at the start).
	const replace = (text: string) => {
		const old = area.value.length;
		const [from, to] = [area.selectionStart, area.selectionEnd];
		const mapped = (at: number, forward: boolean) =>
			old > 0 && (at === old || (forward && at > 0)) ? text.length : 0;
		area.value = characters(text).slice(0, room()).join('');
		const kept = area.value.length;
		if (kept < text.length) area.setSelectionRange(kept, kept);
		else area.setSelectionRange(mapped(from, from !== to), mapped(to, false));
		options.onchange(area.value);
	};
	return {
		setValue(value) {
			if (area.value !== value) replace(value);
		},
		setInvalid(invalid, reason = null) {
			if (invalid) area.setAttribute('aria-invalid', 'true');
			else area.removeAttribute('aria-invalid');
			if (reason) area.setAttribute('aria-description', reason);
			else area.removeAttribute('aria-description');
		},
		edit(change) {
			const next = change(area.value, area.selectionStart, area.selectionEnd);
			const text = area.value.slice(0, next.from) + next.insert + area.value.slice(next.to);
			if (characters(text).length > room()) options.onfull();
			else {
				area.value = text;
				area.setSelectionRange(next.cursor, next.cursor);
				if (next.insert || next.from < next.to) options.onchange(text);
			}
			area.focus();
		},
		focus() {
			area.focus();
		},
		destroy() {
			area.remove();
		}
	};
}
