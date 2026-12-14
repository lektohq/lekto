/**
 * The template editor for tests: a plain text area in place of CodeMirror. Same options and
 * handle as `#lib/templates/codemirror.ts`; `tests/setup.ts` puts it in.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
 */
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
	if (options.autofocus) area.focus();
	return {
		setValue(value) {
			if (area.value !== value) area.value = value;
		},
		setInvalid(invalid, reason = null) {
			if (invalid) area.setAttribute('aria-invalid', 'true');
			else area.removeAttribute('aria-invalid');
			if (reason) area.setAttribute('aria-description', reason);
			else area.removeAttribute('aria-description');
		},
		edit(change) {
			const next = change(area.value, area.selectionStart, area.selectionEnd);
			area.value = next.text;
			area.setSelectionRange(next.cursor, next.cursor);
			options.onchange(next.text);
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
