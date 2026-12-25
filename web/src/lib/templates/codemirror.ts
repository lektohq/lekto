/**
 * The template editor itself: CodeMirror with the colours of `liquid.ts`, completion of
 * values, fields, filters and tags, undo and the usual keys but ⌘↵, which presses the form's
 * main action as in any field. Loaded on demand (`import()`), only where a template is edited;
 * tests replace it with a plain text area (`tests/setup.ts`).
 *
 * It sits in a shadow root, where CodeMirror brings its styles as a constructed style sheet. The
 * theme holds the colours; the reason of an error is the field's `aria-description`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-rules.md`.
 */
import {
	autocompletion,
	completionKeymap,
	type Completion,
	type CompletionContext,
	type CompletionResult
} from '@codemirror/autocomplete';
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import {
	ChangeSet,
	Compartment,
	EditorSelection,
	EditorState,
	RangeSetBuilder,
	StateEffect,
	type Text,
	type Transaction,
	type TransactionSpec
} from '@codemirror/state';
import {
	Decoration,
	EditorView,
	ViewPlugin,
	keymap,
	tooltips,
	type DecorationSet,
	type ViewUpdate
} from '@codemirror/view';
import { characters } from '#lib/characters.ts';
import {
	FILTERS,
	TAGS,
	completionSpot,
	tokenize,
	unclosed,
	type Edit,
	type TokenKind
} from '#lib/templates/liquid.ts';

export interface Completions {
	/** The values with their labels (`contact`, "Contact"). */
	names: readonly { name: string; label: string }[];
	/** The fields the template may use. */
	fields: readonly { key: string; name: string }[];
	/** The filters to offer after `|`; all but `json` where none are given. */
	filters?: readonly { name: string; insert: string }[];
}

export interface EditorOptions {
	parent: HTMLElement;
	value: string;
	onchange: (value: string) => void;
	/** What was to be inserted (`edit`, a completion) does not fit and was left out. */
	onfull: () => void;
	completions: () => Completions;
	/** Of the element that holds the editor. */
	id?: string;
	label?: string;
	invalid?: boolean;
	/** Why the template is invalid, read with the field. */
	reason?: string | null;
	/** The longest template the API takes, in characters as it counts them. */
	maxlength: number;
	autofocus?: boolean;
}

export interface EditorHandle {
	/** Replace the text, unless it is the same. */
	setValue(value: string): void;
	setInvalid(invalid: boolean, reason?: string | null): void;
	/** Change the text at the selection, e.g. `insertValue`, and focus the editor. What does not
	 * fit is left out whole (`onfull`). */
	edit(change: (text: string, from: number, to: number) => Edit): void;
	focus(): void;
	destroy(): void;
}

const KINDS: readonly TokenKind[] = [
	'delimiter',
	'tag',
	'variable',
	'property',
	'filter',
	'string',
	'number',
	'operator',
	'comment'
];
const MARKS = Object.fromEntries(
	KINDS.map((kind) => [kind, Decoration.mark({ class: `tpl-${kind}` })])
) as Record<TokenKind, Decoration>;

function decorations(state: EditorState): DecorationSet {
	const builder = new RangeSetBuilder<Decoration>();
	for (const token of tokenize(state.doc.toString())) {
		if (token.to > token.from) builder.add(token.from, token.to, MARKS[token.kind]);
	}
	return builder.finish();
}

const colours = ViewPlugin.fromClass(
	class {
		decorations: DecorationSet;
		constructor(view: EditorView) {
			this.decorations = decorations(view.state);
		}
		update(update: ViewUpdate) {
			if (update.docChanged) this.decorations = decorations(update.state);
		}
	},
	{ decorations: (plugin) => plugin.decorations }
);

const MONO = "'Geist Mono Variable', ui-monospace, monospace";
const SANS = "'Geist Variable', ui-sans-serif, system-ui, sans-serif";

// The colours of `app.css` (`.tpl-*`), inside the shadow root.
const COLOURS = {
	'.tpl-delimiter, .tpl-operator': { color: 'var(--tpl-delimiter)' },
	'.tpl-tag': { color: 'var(--tpl-tag)', fontWeight: '600' },
	'.tpl-variable': { color: 'var(--tpl-variable)' },
	'.tpl-property': { color: 'var(--tpl-property)' },
	'.tpl-filter': { color: 'var(--tpl-filter)' },
	'.tpl-string': { color: 'var(--tpl-string)' },
	'.tpl-number': { color: 'var(--tpl-number)' },
	'.tpl-comment': { color: 'var(--tpl-delimiter)', fontStyle: 'italic' }
};

const theme = EditorView.theme({
	...COLOURS,
	// The step `text-field` (`app.css`).
	'&': { fontSize: 'var(--text-field)', backgroundColor: 'transparent', color: 'inherit' },
	'&.cm-focused': { outline: 'none' },
	'.cm-scroller': { fontFamily: MONO, lineHeight: '1.5' },
	// As tall as an input (`h-11` with its border) with one line.
	'.cm-content': {
		padding: 'calc((2.75rem - 2px - 1.5em) / 2) 0',
		caretColor: 'var(--foreground)'
	},
	'.cm-line': { padding: '0 1rem' },
	'.cm-tooltip': {
		backgroundColor: 'var(--popover)',
		color: 'var(--popover-foreground)',
		border: '1px solid var(--border)',
		borderRadius: '0.5rem',
		overflow: 'hidden'
	},
	'.cm-tooltip.cm-tooltip-autocomplete > ul': {
		fontFamily: 'var(--font-mono)',
		maxHeight: '14rem'
	},
	'.cm-tooltip.cm-tooltip-autocomplete > ul > li[aria-selected]': {
		backgroundColor: 'var(--accent)',
		color: 'var(--accent-foreground)'
	},
	'.cm-completionDetail': { fontFamily: SANS, color: 'var(--muted-foreground)' }
});

/** The completions at the cursor: values and fields in an expression (in the order of
 * `names`, then the fields), a field's key after `field.`, the next part after `facts.`,
 * filters after `|`, tags after `{%`. A
 * value picked in a `{{` without its `}}` gets it. */
export function completionSource(lists: () => Completions) {
	return (context: CompletionContext): CompletionResult | null => {
		const text = context.state.doc.toString();
		const spot = completionSpot(text, context.pos);
		if (!spot) return null;
		const { names, fields, filters = FILTERS } = lists();
		const close = spot.value && unclosed(text, context.pos) ? ' }}' : '';
		let options: Completion[];
		switch (spot.kind) {
			case 'filter':
				options = filters.map((filter) => ({
					label: filter.name,
					apply: filter.insert,
					detail:
						filter.insert === filter.name ? undefined : filter.insert.slice(filter.name.length),
					type: 'function'
				}));
				break;
			case 'field':
				options = fields.map((field) => ({
					label: field.key,
					apply: field.key + close,
					detail: field.name,
					type: 'property'
				}));
				break;
			case 'tag':
				options = TAGS.map((tag) => ({ label: tag, apply: `${tag} `, type: 'keyword' }));
				break;
			case 'step':
				options = names
					.filter((name) => name.name.startsWith('steps.'))
					.map((name) => {
						const step = name.name.slice('steps.'.length);
						return { label: step, apply: step + close, detail: name.label, type: 'property' };
					});
				break;
			case 'path': {
				// The next part of the path: a value, or a part with more below it (`girocode.`).
				const prefix = spot.path ?? '';
				const next = new Map<string, Completion>();
				for (const name of names) {
					if (!name.name.startsWith(prefix)) continue;
					const [part, ...deeper] = name.name.slice(prefix.length).split('.');
					if (!part || next.has(part)) continue;
					next.set(
						part,
						deeper.length > 0
							? { label: part, apply: `${part}.`, type: 'namespace' }
							: { label: part, apply: part + close, detail: name.label, type: 'property' }
					);
				}
				options = [...next.values()];
				break;
			}
			case 'value':
				options = [
					...names.map((name, index) => ({
						label: name.name,
						apply: name.name + close,
						detail: name.label,
						type: 'variable',
						boost: 99 - index
					})),
					...fields.map((field) => ({
						label: `field.${field.key}`,
						apply: `field.${field.key}${close}`,
						detail: field.name,
						type: 'property',
						boost: 50
					}))
				];
				break;
		}
		return { from: spot.from, options, validFor: /^\w*$/ };
	};
}

// Focus that goes into an editor does not reach the focus trap of bits-ui's dialogs and sheets:
// this listener on the window runs before the trap's on the document.
const roots = new WeakSet<Node>();
window.addEventListener(
	'focusin',
	(event) => {
		const target = event.composedPath()[0];
		if (target instanceof Node && roots.has(target.getRootNode())) event.stopPropagation();
	},
	{ capture: true }
);

/** Where a completion list may go: within the dialog the editor is in; the list opens above
 * where there is no room below. */
function tooltipSpace(host: HTMLElement) {
	const dialog = host.closest('[role="dialog"]')?.getBoundingClientRect();
	return {
		top: Math.max(0, dialog?.top ?? 0),
		left: Math.max(0, dialog?.left ?? 0),
		bottom: Math.min(window.innerHeight, dialog?.bottom ?? window.innerHeight),
		right: Math.min(window.innerWidth, dialog?.right ?? window.innerWidth)
	};
}

function attributes(
	options: EditorOptions,
	invalid: boolean,
	reason: string | null
): Record<string, string> {
	const result: Record<string, string> = {
		'aria-multiline': 'true',
		spellcheck: 'false',
		autocorrect: 'off',
		autocapitalize: 'off'
	};
	if (options.label) result['aria-label'] = options.label;
	if (invalid) result['aria-invalid'] = 'true';
	if (reason) result['aria-description'] = reason;
	return result;
}

/** How CodeMirror names the change of a completion; `edit` names its own so. */
const WHOLE = 'input.complete';
/** What such a change inserts did not fit. */
const leftOut = StateEffect.define<null>();

/** No change makes the text longer than `max` characters; one that makes it no longer than it is
 * always goes. Of what is typed or pasted the text keeps what fits, cut from its end, as a field
 * with a `maxlength` does, the cursor after it; what an edit or a completion inserts is left out. */
function withinLength(transaction: Transaction, max: number): Transaction | TransactionSpec {
	if (!transaction.docChanged) return transaction;
	const length = (text: Text) => characters(text.toString()).length;
	const room = Math.max(max, length(transaction.startState.doc));
	let over = length(transaction.newDoc) - room;
	if (over <= 0) return transaction;
	if (transaction.isUserEvent(WHOLE)) return { effects: leftOut.of(null) };
	const parts: { from: number; to: number; insert: string }[] = [];
	transaction.changes.iterChanges((from, to, _fromB, _toB, inserted) =>
		parts.push({ from, to, insert: inserted.toString() })
	);
	for (let index = parts.length - 1; index >= 0 && over > 0; index--) {
		const inserted = characters(parts[index].insert);
		const kept = inserted.slice(0, Math.max(0, inserted.length - over));
		parts[index].insert = kept.join('');
		over -= inserted.length - kept.length;
	}
	const changes = ChangeSet.of(parts, transaction.startState.doc.length);
	const last = parts.at(-1)!;
	return {
		changes,
		selection: EditorSelection.cursor(changes.mapPos(last.to, 1)),
		scrollIntoView: true
	};
}

/** CodeMirror's usual keys but ⌘↵ (Ctrl+Enter elsewhere), which is left to the form's main
 * action (`pressOnKey`); Enter starts a new line. */
const KEYS = defaultKeymap.filter((binding) => binding.key !== 'Mod-Enter');

export function mountTemplateEditor(options: EditorOptions): EditorHandle {
	const content = new Compartment();
	const max = options.maxlength;
	const host = document.createElement('div');
	if (options.id) host.id = options.id;
	options.parent.append(host);
	const root = host.attachShadow({ mode: 'open' });
	roots.add(root);
	const view = new EditorView({
		parent: root,
		root,
		state: EditorState.create({
			doc: options.value,
			extensions: [
				history(),
				keymap.of([...completionKeymap, ...KEYS, ...historyKeymap]),
				autocompletion({ override: [completionSource(options.completions)], icons: false }),
				tooltips({ tooltipSpace: () => tooltipSpace(host) }),
				EditorView.lineWrapping,
				EditorState.transactionFilter.of((transaction) => withinLength(transaction, max)),
				content.of(
					EditorView.contentAttributes.of(
						attributes(options, Boolean(options.invalid), options.reason ?? null)
					)
				),
				colours,
				theme,
				EditorView.updateListener.of((update) => {
					if (update.docChanged) options.onchange(update.state.doc.toString());
					const effects = update.transactions.flatMap((transaction) => transaction.effects);
					if (effects.some((effect) => effect.is(leftOut))) options.onfull();
				})
			]
		})
	});
	if (options.autofocus) {
		view.dispatch({ selection: { anchor: view.state.doc.length } });
		view.focus();
	}
	return {
		setValue(value) {
			const current = view.state.doc.toString();
			if (value === current) return;
			view.dispatch({ changes: { from: 0, to: current.length, insert: value } });
		},
		setInvalid(invalid, reason = null) {
			view.dispatch({
				effects: content.reconfigure(
					EditorView.contentAttributes.of(attributes(options, invalid, reason))
				)
			});
		},
		edit(change) {
			const { main } = view.state.selection;
			const next = change(view.state.doc.toString(), main.from, main.to);
			view.dispatch({
				changes: { from: next.from, to: next.to, insert: next.insert },
				selection: { anchor: next.cursor },
				userEvent: WHOLE
			});
			view.focus();
		},
		focus() {
			view.focus();
		},
		destroy() {
			view.destroy();
			host.remove();
		}
	};
}
