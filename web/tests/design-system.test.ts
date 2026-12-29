// The rules of web/DESIGN.md that a machine can check, over every component, page and module: each
// case is named after the rule it holds. An exception needs its line in DESIGN.md ("Exceptions")
// where it breaks a rule of the tokens; the lists of exceptions may only shrink.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import css from '../src/app.css?raw';
import { describe, expect, it } from 'vitest';
import de from '../messages/de.json';
import en from '../messages/en.json';
import index from '../COMPONENTS.md?raw';
import design from '../DESIGN.md?raw';
import { buttonVariants } from '../src/lib/components/ui/button/button.svelte';
import { OPERATIONS } from '../src/lib/token-rights.ts';
import {
	asComponent,
	attributesOf,
	carries,
	classesOf,
	classRule,
	components,
	elementRule,
	elementsOf,
	line,
	modules,
	nodesOf,
	objectWith,
	offenders,
	product,
	sets,
	slug,
	tagOf,
	tags,
	treeOf,
	utility,
	type Node,
	type Rule,
	type Utility
} from './sources.ts';

/** Files whose markup may break a rule, by rule, as DESIGN.md ("Exceptions") lists them. */
const EXCEPTIONS = {
	// The wordmark's size on the sign-in and the error page.
	fontSize: new Set(['/src/routes/login/+page.svelte', '/src/routes/+error.svelte']),
	// The sign-in page's fields: larger, the code to type in large digits.
	fieldHeight: new Set(['/src/routes/login/+page.svelte']),
	// Frames whose rows or buttons pad themselves top and bottom; the frame pads the sides.
	flushPadding: new Set(['/src/lib/components/SelectionBar.svelte']),
	// A size or a place that comes from data or is measured (zoom, durations, bars, columns),
	// and a value from data that a class reads as a custom property (`--depth`, `--steps`).
	inlineStyle: new Set([
		'/src/lib/components/ColorPicker.svelte',
		'/src/lib/components/FilterValues.svelte',
		'/src/lib/components/PageViewer.svelte',
		'/src/lib/components/PeriodFacet.svelte',
		'/src/lib/components/TagPickerList.svelte',
		'/src/lib/components/TagsPanel.svelte',
		'/src/lib/components/document/CodeThumb.svelte',
		'/src/lib/components/document/DocumentFiles.svelte',
		'/src/lib/components/document/PageImages.svelte',
		'/src/lib/components/document/ProcessingBand.svelte',
		'/src/lib/components/document/ProcessingGraph.svelte',
		'/src/lib/components/document/StepDetails.svelte',
		'/src/lib/components/documents/StreamView.svelte',
		'/src/lib/components/system/AutomationTab.svelte',
		'/src/lib/components/Meter.svelte',
		'/src/lib/components/VerdictBar.svelte',
		'/src/routes/(app)/documents/+page.svelte'
	]),
	// A colour as a value: the fingerprint of a file from its hash, the start of a tag's own
	// colour and the themes' grounds its contrast is computed against, the browser's bars.
	colourValue: new Set([
		'/src/lib/components/ColorPicker.svelte',
		'/src/lib/components/document/DocumentFiles.svelte',
		'/src/lib/colors.ts',
		'/src/lib/theme-color.ts'
	]),
	// Paper, logos and the QR code on white; the overlays of shadcn's dialogs.
	palette: new Set([
		'/src/lib/components/document/CodeThumb.svelte',
		'/src/lib/components/DocumentThumb.svelte',
		'/src/lib/components/PageViewer.svelte',
		'/src/lib/components/TotpCard.svelte',
		'/src/lib/components/ContactAvatar.svelte',
		'/src/lib/components/ui/layer-look.ts'
	]),
	// The browser's clock: a token's last day ends at midnight in the browser's time; else a moment,
	// no day (how long a step runs or has left, how long ago, the latest minute a field takes).
	browserClock: new Set([
		'/src/lib/components/TokensCard.svelte',
		'/src/lib/components/document/DocumentProcessing.svelte',
		'/src/lib/components/document/ReceiptEdit.svelte',
		'/src/lib/components/system/JobsTab.svelte',
		'/src/lib/file-passport.ts',
		'/src/lib/step-look.ts',
		'/src/routes/(app)/dev/components/+page.svelte'
	])
} as const;

/** Where the eye (`scan-eye`) stands, which only ever means "show in the Beam" (DESIGN.md, "Beam"):
 * before a document's title and before "Woher gelernt?". */
const EYE = new Set([
	'/src/lib/components/BeamTitle.svelte',
	'/src/lib/components/IdentifiersEditor.svelte',
	'/src/lib/components/document/PageEditor.svelte'
]);

/** Where a link to one document stands (DESIGN.md, "Beam"): the cards and rows of the lists (the
 * trash's titles too) and the stream's chips build it for `DocumentLink`; "Dokument öffnen" of the
 * Beam; the mark "Im Eingang", the paging through the inbox and Shift+Enter on a row of a list.
 * Elsewhere a document's title opens the Beam (`BeamTitle`). */
const DOCUMENT_LINKS = new Set([
	'/src/lib/components/DocumentCard.svelte',
	'/src/lib/components/DocumentRow.svelte',
	'/src/lib/components/InboxRow.svelte',
	'/src/lib/components/documents/StreamView.svelte',
	'/src/lib/components/Beam.svelte',
	'/src/lib/components/InboxMark.svelte',
	'/src/lib/components/document/DocumentPlace.svelte',
	'/src/routes/(app)/documents/+page.svelte',
	'/src/routes/(app)/documents/[id]/+page.svelte',
	'/src/routes/(app)/documents/trash/+page.svelte',
	'/src/routes/(app)/inbox/+page.svelte'
]);
const DOCUMENT_LINK = /documentHref\(/;

/** Where a chip toggles on its own (DESIGN.md, "Tabs and switches"): several at once or none, the
 * channels of the automation, the quick picks of a period and the values of a filter; the style
 * guide shows it. One of a few, always one, is `Segmented`. */
const TOGGLE_CHIPS = new Set([
	'/src/lib/components/FacetChips.svelte',
	'/src/lib/components/FilterPanel.svelte',
	'/src/lib/components/PeriodFacet.svelte',
	'/src/lib/components/system/AutomationTab.svelte',
	'/src/lib/components/system/ConfigurationTab.svelte',
	'/src/routes/(app)/dev/components/+page.svelte'
]);

/** Where the owl stands (DESIGN.md, "Logo and owl"): the sign-in, the page that does not exist,
 * and through `EmptyNote` the inbox with nothing waiting and the documents before the first one;
 * the style guide shows it. */
const MASCOT = new Set([
	'/src/lib/components/EmptyNote.svelte',
	'/src/routes/login/+page.svelte',
	'/src/routes/+error.svelte'
]);
const MASCOT_NOTES = new Set([
	'/src/routes/(app)/inbox/+page.svelte',
	'/src/routes/(app)/documents/+page.svelte',
	'/src/routes/(app)/dev/components/+page.svelte'
]);

/** Who compares a key itself (DESIGN.md, "Keyboard shortcuts"), with the reason: a widget whose
 * keys are its own, not a shortcut of the page. Every other key comes from `lib/shortcuts.ts`. */
const OWN_KEYS = new Map([
	['/src/lib/components/ChipInput.svelte', 'Enter and Esc of its field'],
	['/src/lib/components/IdentifiersEditor.svelte', 'Enter in its field'],
	['/src/lib/components/PeriodInput.svelte', 'Enter in its field'],
	['/src/lib/components/FilterSearch.svelte', 'the arrows, Enter and Esc of its list of values'],
	['/src/lib/components/IconPickerPanel.svelte', 'the arrows of its grid (`lib/grid-keys.ts`)'],
	[
		'/src/lib/components/document/PageEditor.svelte',
		'the arrows of its grid, B and Enter on a page, which its footer names'
	],
	['/src/lib/components/Beam.svelte', '← and → through its documents, as its arrows do'],
	['/src/lib/components/PageViewer.svelte', '`=`, the `+` without Shift of an English keyboard'],
	['/src/lib/global-keys.ts', 'Esc that lets go of G, and the modifiers G waits through'],
	['/src/lib/tips.svelte.ts', 'Tab, which moves the focus'],
	['/src/lib/components/InfoTip.svelte', 'Enter and Space on its button, no `button` element'],
	['/src/lib/disabled-when.ts', 'the keys that press or open the control it holds'],
	['/src/lib/focus-keeper.ts', 'a key still held, which pressed what is gone']
]);

/** A key of one's own: compared by hand (`event.key === 'n'`, also from a list or a `switch`),
 * a key asked for by its text or by a name that is no shortcut (`isShortcut(event, EDIT)`), or
 * only the first key of a shortcut, whose others would stand in the dialog and do nothing. */
const OWN_KEY = [
	/\b(?:event|e)\.key\b(?:\.toLowerCase\(\))?\s*[!=]==?\s*['"`]|['"`]\s*[!=]==?\s*(?:event|e)\.key\b/,
	/\.(?:has|includes)\((?:event|e)\.key\)|\bswitch\s*\(\s*(?:event|e)\.key\b/,
	/\b(?:is(?:Named)?Shortcut|shortcutWay|wayOf)\(\s*[^,()]+,(?!\s*(?:SHORTCUTS|shortcut)\b)/,
	/\bis(?:Named)?Key\(\s*[^,()]+,\s*['"`]/,
	/\.keys\[0\]/
];

/** The editor of a lens, narrow beside the list: its field is 36 pixels high. */
const LENS_EDITOR = '/src/lib/components/LensEditor.svelte';

/** Where a `Progress` stands (DESIGN.md, "Choosing many"): the selection bars of a run on many,
 * the summary of an upload, and the way to the classifier's next training. */
const PROGRESS = new Set([
	'/src/lib/components/BulkHint.svelte',
	'/src/lib/components/rules/RuleApplyBar.svelte',
	'/src/lib/components/UploadSummary.svelte',
	'/src/lib/components/system/ClassifierTab.svelte',
	// The living style guide shows every part once.
	'/src/routes/(app)/dev/components/+page.svelte'
]);
/** Components DESIGN.md names that the living style guide does not show for themselves: parts
 * of one feature (the document view, the rule editor, the system page, the app's frame), and
 * parts it shows inside another. This list may only shrink; a new component is added to
 * `/dev/components` first (DESIGN.md, "Enforcement"). */
const NOT_IN_STYLE_GUIDE = [
	'AppShell',
	'AssignmentList',
	'AsyncForm',
	'AutomationTab',
	'BackLink',
	'Beam',
	'CandidateSources',
	'CardFields',
	'ChannelDryRun',
	'ChannelHead',
	'ChannelLines',
	'ChannelLogBar',
	'ChannelRulesList',
	'ChannelSection',
	'ChannelStatus',
	'CodeThumb',
	'ComputedField',
	'ComputedValuesTab',
	'ConditionGroup',
	'ConditionTree',
	'ConfirmFooter',
	'CreateOffer',
	'DocumentFiles',
	'DocumentLink',
	'DocumentPages',
	'DocumentPlace',
	'DocumentThumb',
	'DocumentVersions',
	'DocumentsBulkBar',
	'FacetChips',
	'FilingBox',
	'FilterPanel',
	'GlobalShortcuts',
	'GroupChips',
	'InboxMark',
	'InboxRow',
	'LanguageChoices',
	'LateTitle',
	'LensEditor',
	'LensOrder',
	'Mascot',
	'MasterPages',
	'ModeSelect',
	'NamesLine',
	'OriginCard',
	'PageEditor',
	'PageImages',
	'PageTitle',
	'PageViewer',
	'PdfViewer',
	'PeriodFacet',
	'PhoneEditorBar',
	'PickerShell',
	'ProcessingBand',
	'ProcessingGraph',
	'ProposeDialog',
	'ReferencePicker',
	'RejectProposalDialog',
	'RuleApplyBar',
	'RuleEffectChange',
	'RuleHeader',
	'RuleListRow',
	'RuleRow',
	'RuleTakerRows',
	'RuleView',
	'SeparationDetails',
	'SharedWaiting',
	'ShortcutsDialog',
	'SteadyText',
	'StepDetails',
	'StreamView',
	'TagChips',
	'TagPickerDialog',
	'TagPickerList',
	'TagsPanel',
	'TemplateEditor',
	'TemplateInput',
	'ThemeChoices',
	'TitlePatternBadge',
	'TotpCard',
	'UnsavedGuard',
	'VersionUpload'
];
/** Popovers drawn outside `ui/`: they use the component's shadow (DESIGN.md, "Radius, borders,
 * shadows"). This list may only shrink. */
const POPOVERS = new Set([
	'/src/lib/components/InfoTip.svelte',
	'/src/lib/components/DateInput.svelte',
	'/src/lib/components/Select.svelte'
]);

/** The shadows DESIGN.md names besides them: the chosen option's pill of `Segmented`, the paper
 * of the viewer's pages, "Nach oben" floating over the content. */
const SHADOWS = new Set([
	'/src/lib/components/Segmented.svelte',
	'/src/lib/components/PageViewer.svelte',
	'/src/lib/components/pages/PageTile.svelte',
	'/src/lib/components/ToTop.svelte'
]);

/** The master data tabs and what each shows below its search (DESIGN.md, "Master data tabs"). */
const MASTER_PAGE = '/src/routes/(app)/admin/master-data/+page.svelte';
const MASTER_PANELS = ['MasterDataList', 'TagsPanel', 'FieldsPanel', 'IdentifiersPanel'];

/** The start of a class that takes a colour. */
const COLOURED =
	'^(?:text|bg|border(?:-[xytrblse])?|divide|ring(?:-offset)?|outline|decoration|(?:drop-|inset-|text-)?shadow|fill|stroke|accent|caret|placeholder|from|via|to)-';
/** A colour of Tailwind's palette. */
const PALETTE = new RegExp(
	`${COLOURED}(?:white|black|(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\\d+)(?!\\w)`
);

/** Whether a component takes a `title` of its own (`let { title } = $props()`), which it shows
 * as text: on any other a `title` falls through its rest props to an element. */
function takesTitle(source: string): boolean {
	const instance = treeOf(source).instance?.content;
	return (
		nodesOf(instance, (node) => {
			const init = node.init as Node | undefined;
			const id = node.id as Node | undefined;
			return (
				node.type === 'VariableDeclarator' &&
				init?.type === 'CallExpression' &&
				(init.callee as Node).name === '$props' &&
				id?.type === 'ObjectPattern' &&
				(id.properties as Node[]).some((property) => (property.key as Node)?.name === 'title')
			);
		}).length > 0
	);
}

/** The components, by file name, that take a `title` of their own. */
const TITLED = new Set(
	Object.entries(components)
		.filter(([, source]) => takesTitle(source))
		.map(([path]) => path.slice(path.lastIndexOf('/') + 1, -'.svelte'.length))
);

/** The native titles of a file's markup: on an element, or on a component that hands it to one
 * (a namespaced one like `Table.Cell` always does, and so may the one `<svelte:component>`
 * stands for), written as an attribute or spread with an object of the markup or the script;
 * and the `<title>` of an SVG, which is its tooltip (in `<svelte:head>` it is the page's, and
 * another kind of node). */
function nativeTitles(source: string): string[] {
	const tree = treeOf(source);
	const objects = new Set(
		nodesOf(
			[tree.instance, tree.module],
			(node) => node.type === 'VariableDeclarator' && objectWith(node.init as Node, 'title')
		).map((node) => (node.id as Node).name ?? '')
	);
	return nodesOf(tree.fragment, (node) => {
		if (node.type === 'RegularElement' && node.name === 'title') return true;
		if (['RegularElement', 'SvelteElement', 'SvelteComponent'].includes(node.type ?? '')) {
			return carries(node, 'title', objects);
		}
		return (
			node.type === 'Component' && carries(node, 'title', objects) && !TITLED.has(node.name ?? '')
		);
	}).map((node) => (node.name === 'title' ? '<title>' : `<${node.name} title>`));
}

/** The bodies of the snippets named `name` in `source`, the snippets inside them included. */
function snippets(source: string, name: string): string[] {
	const found: string[] = [];
	const start = `{#snippet ${name}(`;
	for (let at = source.indexOf(start); at !== -1; at = source.indexOf(start, at + 1)) {
		let depth = 0;
		const tokens = /\{#snippet\b|\{\/snippet\}/g;
		tokens.lastIndex = at;
		for (let token = tokens.exec(source); token; token = tokens.exec(source)) {
			depth += token[0] === '{/snippet}' ? -1 : 1;
			if (depth === 0) {
				found.push(source.slice(at, token.index));
				break;
			}
		}
	}
	return found;
}

/** Whether a class is the radius of a box: one with padding on all sides beside it. */
const box = ({ core }: Utility, beside: Utility[]) =>
	/^rounded-(?:lg|xl|2xl)$/.test(core) &&
	(sets(beside, /^p-\d/) || (sets(beside, /^px-\d/) && sets(beside, /^py-\d/)));

/** Shows by samples what a rule on classes refuses, and what it lets pass. */
function shows(rule: Rule, refused: string[], passed: string[]): void {
	const hit = (classes: string) => rule(`<p class="${classes}"></p>`, 'Sample.svelte') !== null;
	expect({ refused: refused.filter(hit), passed: passed.filter(hit) }).toEqual({
		refused,
		passed: []
	});
}

describe('the design system (web/DESIGN.md)', () => {
	it('is held in modules as in components', () => {
		// A module of classes (`tones.ts`) shows as much as a component; what a test uses does not.
		expect(Object.keys(product)).toEqual(
			expect.arrayContaining(['/src/lib/tones.ts', '/src/lib/components/Chip.svelte'])
		);
		expect(Object.keys(product).filter((path) => /\/testing\/|\.test\./.test(path))).toEqual([]);
	});

	it('names its exceptions in DESIGN.md, and none that is gone', () => {
		const start = design.indexOf('\n## Exceptions\n');
		const where = design
			.slice(start, design.indexOf('\n## ', start + 1))
			.split('\n')
			.filter((text) => text.startsWith('| '))
			.map((text) => text.split('|')[1]);
		const PAGES: Record<string, string> = {
			'/src/routes/login/+page.svelte': 'sign-in page',
			'/src/routes/+error.svelte': 'error page',
			'/src/routes/(app)/documents/+page.svelte': 'documents page'
		};
		const excepted = [...new Set(Object.values(EXCEPTIONS).flatMap((paths) => [...paths]))];
		const named = (path: string) =>
			PAGES[path] ?? path.replace(/^\/src\/(?:.*\/(?=[A-Z])|lib\/components\/(?=ui)|)/, '');
		const missing = excepted
			.map((path) => named(path).replace(/\.svelte$/, ''))
			.filter((name) => !where.some((text) => text.toLowerCase().includes(name.toLowerCase())));
		expect(missing).toEqual([]);
		const components = where.flatMap((text) => text.match(/(?<=[`/])[A-Z]\w+(?=[.`])/g) ?? []);
		expect(components.length).toBeGreaterThan(10);
		const files = excepted.map((path) =>
			path
				.split('/')
				.at(-1)!
				.replace(/\.svelte$/, '')
		);
		expect(components.filter((name) => !files.includes(name))).toEqual([]);
	});

	it('takes font sizes from the type scale only', () => {
		// "Typography": neither a size in brackets, however it is written, nor a step of Tailwind's
		// beyond the scale (`text-xl` and up).
		const outside = classRule(/^text-(?:\[|\(length:|(?:xl|[2-9]xl)(?!\w))/);
		const byHand = /\bfont-size:/;
		shows(
			outside,
			[
				'text-[13px]',
				'sm:text-[1.1rem]',
				'text-[.8rem]',
				'text-[calc(1rem+1px)]',
				'text-[length:var(--size)]',
				'text-(length:--size)',
				'text-xl',
				'md:text-2xl/8'
			],
			['text-lg', 'text-meta', 'text-(--chip-fg)']
		);
		expect(byHand.test('class="flex [font-size:13px]"')).toBe(true);
		expect(
			offenders((source, path) => outside(source, path) ?? line(source, byHand), {
				except: EXCEPTIONS.fontSize
			})
		).toEqual([]);
	});

	it('writes what one types in the step of the fields, or larger', () => {
		// "Fields": under a finger that step is 16 px (`app.css`); iOS zooms into smaller text.
		const natives = ['input', 'textarea', 'select', 'CommandPrimitive.Input', 'DatePicker.Input'];
		const fields = ['Input', 'Textarea', 'Select', 'SearchField', 'SearchSelect', 'Command.Input'];
		// No text to type: a box to tick, a file, a colour, a field nobody sees.
		const silent = (tag: string) =>
			/\stype="(?:checkbox|radio|file|color|hidden)"|\schecked=|\shidden\b/.test(tag);
		// `FIELD`, the look of every field, brings the step.
		const stepped = (node: Node, classes: Utility[]) =>
			sets(classes, 'text-field') ||
			nodesOf(attributesOf(node), ({ type, name }) => type === 'Identifier' && name === 'FIELD')
				.length > 0;
		const smaller = ({ core, variants }: Utility) =>
			/^text-(?:nano|micro|xs|meta|sm|md|base)(?!\w)/.test(core) && !variants.includes('file');
		const small = (source: string): string | null => {
			const typed = elementsOf(source, ...natives).filter((node) => !silent(tagOf(node, source)));
			const found =
				typed.find((node) => !stepped(node, classesOf(node, source))) ??
				[...typed, ...elementsOf(source, ...fields)].find((node) =>
					classesOf(node, source).some(smaller)
				);
			return found ? tagOf(found, source) : null;
		};
		expect(offenders(small, { files: components })).toEqual([]);
		expect(small('<input class="h-8 px-3" />')).not.toBeNull();
		expect(small('<textarea class={cn(FIELD, "md:text-sm")}></textarea>')).not.toBeNull();
		expect(small('<Input class="font-mono text-meta" />')).not.toBeNull();
		expect(small('<Input class="font-mono text-2xl" />')).toBeNull();
		expect(small('<input class={cn(FIELD, "file:text-sm")} />')).toBeNull();
		expect(small('<input type="file" class="hidden" />')).toBeNull();
		expect(modules['/src/lib/components/ui/field-look.ts']).toMatch(
			/ FIELD =\s*'[^']*\btext-field /
		);
		// The editor of a template draws its text itself.
		expect(modules['/src/lib/templates/codemirror.ts']).toContain("fontSize: 'var(--text-field)'");
	});

	it('keeps what floats within the room it has', () => {
		// "Dialogs, sheets, editors", a low window: higher than its room, it would stand over the
		// window's edge. The base of a kind limits it, or who takes the kind from bits-ui itself;
		// an own limit stays below that. A tooltip is a line or two.
		const over = (source: string): string | null => {
			const own =
				/import \{[^}]*\b(?:Popover|DropdownMenu|Select|DatePicker)\b[^}]*\} from 'bits-ui'/;
			const kinds = ['Popover', 'DropdownMenu', 'Select', 'DatePicker'].flatMap((kind) =>
				['.Content', '.SubContent', 'Primitive.Content', 'Primitive.SubContent'].map(
					(part) => kind + part
				)
			);
			const high = elementsOf(source, ...kinds).find((node) => {
				const classes = classesOf(node, source);
				const limits = own.test(source) || sets(classes, /^max-h-/);
				return limits && !sets(classes, /^max-h-.*-available-height\)/);
			});
			return high ? tagOf(high, source) : null;
		};
		expect(offenders(over, { files: components })).toEqual([]);
		const popover = (from: string, classes: string) =>
			over(
				`<script>import { Popover } from '${from}';</script>` +
					`<Popover.Content class="${classes}">x</Popover.Content>`
			);
		expect(popover('bits-ui', 'w-72')).not.toBeNull();
		expect(popover('bits-ui', 'max-h-(--bits-popover-content-available-height)')).toBeNull();
		expect(popover('#lib/components/ui/popover/index.ts', 'w-72')).toBeNull();
		expect(popover('#lib/components/ui/popover/index.ts', 'max-h-96')).not.toBeNull();
	});

	it('leaves nothing to scroll between a head and a foot in a low window', () => {
		// "Dialogs, sheets, editors", a low window: the frame of a phone (`phoneFrame`), or the
		// layer scrolls as a whole (`LAYER_BODY`; a sheet needs `low:overflow-y-auto` for it).
		const pinched = (source: string): string | null => {
			if (/\bphoneFrame\b/.test(source)) return null;
			for (const layer of elementsOf(source, 'Dialog.Content', 'Sheet.Content')) {
				const whole = classesOf(layer, source).some(
					({ core, variants }) => core === 'overflow-y-auto' && variants.includes('low')
				);
				const inside = nodesOf(layer.fragment, (node) => Array.isArray(node.attributes));
				for (const node of inside) {
					const classes = classesOf(node, source);
					if (sets(classes, 'min-h-0') && sets(classes, 'overflow-y-auto'))
						return tagOf(node, source);
					if (
						layer.name === 'Sheet.Content' &&
						!whole &&
						/\bLAYER_BODY\b/.test(tagOf(node, source))
					)
						return 'a sheet that does not scroll itself';
				}
			}
			return null;
		};
		expect(offenders(pinched, { files: components })).toEqual([]);
		const layer = (name: string, own: string, body: string) =>
			`<${name}.Content class="${own}"><h2>x</h2><div class=${body}>x</div></${name}.Content>`;
		expect(pinched(layer('Dialog', '', '"min-h-0 overflow-y-auto"'))).not.toBeNull();
		expect(pinched(layer('Dialog', '', "{cn(LAYER_BODY, 'px-5')}"))).toBeNull();
		expect(pinched(layer('Sheet', '', '{LAYER_BODY}'))).not.toBeNull();
		expect(pinched(layer('Sheet', 'low:overflow-y-auto', '{LAYER_BODY}'))).toBeNull();
	});

	it('takes gaps, paddings, margins and the edges of a square from the steps only', () => {
		// "Spacing and layout". What `ui/` draws is shadcn's; a share, a part of the font size and
		// what is computed (`calc()`, a safe area) is no step.
		const odd = classRule(
			/^-?(?:(?:gap|space)(?:-[xy])?|[pm][xytrblse]?|size)-\[\d*\.?\d+(?:px|rem)\]$/
		);
		shows(
			odd,
			['gap-[18px]', 'sm:-mt-[0.65rem]', 'space-y-[5px]', 'size-[30px]'],
			['gap-4.5', '-mt-2', 'size-[1.2em]', 'p-[12%]', 'pb-[max(1rem,env(safe-area-inset-bottom))]']
		);
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : odd(source, path)))
		).toEqual([]);
	});

	it('uses only the radii DESIGN.md gives a role', () => {
		const table = design.slice(
			design.indexOf('## Radius, borders, shadows'),
			design.indexOf('All radii come from')
		);
		const named = new Set([...table.matchAll(/`rounded-([a-z0-9]+)`/g)].map((match) => match[1]));
		expect([...named].toSorted()).toEqual(['2xl', 'full', 'lg', 'md', 'sm', 'xl', 'xs']);
		// At every corner or at some, or none; without a step it is a fixed 0.25rem, not from
		// `--radius`.
		const token = new RegExp(
			`^rounded(?:-(?:[trblse]|[tb][lr]|[se][se]))?-(?:none|${[...named].join('|')})$`
		);
		const outside = classRule(({ core }) => /^rounded(?:-|$)/.test(core) && !token.test(core));
		shows(
			outside,
			['rounded', 'sm:rounded-t', 'rounded-3xl', 'rounded-t-[10px]', 'hover:rounded-(--own)'],
			['rounded-lg', 'max-sm:rounded-2xl', 'rounded-b-xs', 'rounded-tl-xl', 'rounded-none']
		);
		expect(offenders(outside)).toEqual([]);
	});

	it('takes shadows from the tokens only, and the few DESIGN.md names', () => {
		const shadow = /^(?:(?:drop|inset|text)-)?shadow(?:-|$)/;
		const token = /^shadow-(?:sm|md|lg|pinned|none)$/;
		const outside = classRule(({ core }) => shadow.test(core) && !token.test(core));
		shows(
			outside,
			['shadow', 'sm:shadow-2xs', 'shadow-[0_0_4px]', 'shadow-(--own)', 'shadow-black/20'],
			['shadow-md', 'hover:shadow-none', 'transition-shadow']
		);
		expect(offenders(outside)).toEqual([]);
		const any = classRule(({ core }) => shadow.test(core) && core !== 'shadow-none');
		shows(any, ['sm:shadow-md', 'shadow-pinned', 'drop-shadow-md'], ['shadow-none']);
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : any(source, path)), {
				except: [...POPOVERS, ...SHADOWS]
			})
		).toEqual([]);
	});

	it('moves only where motion is wanted: spins, pulses, turns and what opens are motion-safe', () => {
		// DESIGN.md, "Motion"; the shadcn primitives in ui/ too. What opens (a dialog, a sheet, a
		// menu, a popover) may fade in any case; it grows or slides in only where motion is wanted.
		const enters = /^(?:zoom-(?:in|out)|slide-(?:in-from|out-to))-/;
		const runs = /^animate-(?!(?:in|out|none)$)/;
		// `transition` and `transition-all` take the place and the size with them.
		const turns =
			/^transition(?:$|-all$|-transform$|-\[[^\]]*(?:transform|translate|rotate|scale))/;
		// A turn may instead be stopped for reduced motion, behind the same variants; its colors
		// may go on.
		const stopped = ({ variants }: Utility, beside: Utility[]) =>
			beside.some(
				(other) =>
					/^transition-(?:none|colors)$/.test(other.core) &&
					other.variants.join() === [...variants, 'motion-reduce'].join()
			);
		const moves = classRule(
			(own, beside) =>
				!own.variants.includes('motion-safe') &&
				(enters.test(own.core) ||
					runs.test(own.core) ||
					(turns.test(own.core) && !stopped(own, beside)))
		);
		shows(
			moves,
			[
				'animate-spin',
				'group-hover:animate-pulse',
				'animate-[wiggle_1s_infinite]',
				'transition-transform',
				'sm:transition-transform motion-reduce:transition-none',
				'transition-[transform,width]',
				'transition duration-200',
				'transition-all',
				'data-[state=open]:zoom-in-95',
				'data-[side=left]:data-[state=open]:slide-in-from-left-10'
			],
			[
				'sm:motion-safe:animate-spin',
				'animate-in fade-in-0 motion-reduce:animate-none',
				'motion-safe:transition-transform',
				'transition-transform motion-reduce:transition-none',
				'transition-all motion-reduce:transition-colors',
				'transition-colors',
				'transition-[color,box-shadow]',
				'motion-safe:data-[state=open]:zoom-in-95'
			]
		);
		expect(offenders(moves)).toEqual([]);
	});

	it('sticks things only below the header, at its offsets', () => {
		// DESIGN.md, "Sticky heads": right below it, on the line of the tools, with room, or
		// where the page says for the title of a group; the header itself at the top.
		const SHELL = '/src/lib/components/AppShell.svelte';
		const off = (...offsets: string[]) =>
			classRule(
				({ core }, beside) =>
					/^-?(?:top|inset(?:-y)?)-/.test(core) && !offsets.includes(core) && sets(beside, 'sticky')
			);
		const below = off('top-16', 'top-18', 'top-20', 'top-(--group-top)');
		shows(
			below,
			['sticky top-4', 'top-[70px] sm:sticky', 'sticky lg:top-24', 'sticky -top-2'],
			['sticky top-16', 'sticky top-(--group-top)', 'sticky left-0', 'absolute top-4']
		);
		expect(offenders(below, { except: [SHELL] })).toEqual([]);
		expect(off('top-0')(components[SHELL], SHELL)).toBeNull();
	});

	it('gives every action of a selection bar its icon', () => {
		// DESIGN.md, "Choosing many": the actions are tools, each with its icon before its word.
		const icon = /<[A-Z]\w*\b[^>]*aria-hidden="true"/;
		const controls = /<Button\b[\s\S]*?<\/Button>|<a\b[^>]*buttonVariants[\s\S]*?<\/a>/g;
		expect(
			offenders((source) => {
				if (!source.includes('<SelectionBar')) return null;
				for (const name of ['actions', 'trail', 'pageActions']) {
					for (const body of snippets(source, name)) {
						const bare = (body.match(controls) ?? []).find((control) => !icon.test(control));
						if (bare) return bare.split('\n')[0];
					}
				}
				return null;
			})
		).toEqual([]);
	});

	it('takes colours from the tokens, not from the palette of Tailwind', () => {
		const palette = classRule(PALETTE);
		shows(
			palette,
			['text-red-500', 'sm:border-l-red-500', 'divide-gray-200', 'shadow-black/20', 'bg-white'],
			['text-lane-red-foreground', 'bg-(--tag-red)', 'whitespace-nowrap', 'border-border']
		);
		expect(offenders(palette, { except: EXCEPTIONS.palette })).toEqual([]);
	});

	it('has one page title: <h1> only in PageTitle', () => {
		expect(
			offenders((source) => line(source, /(?<!`)<h1[\s>]/), {
				except: ['/src/lib/components/page/PageTitle.svelte']
			})
		).toEqual([]);
	});

	it('draws every table with ui/table', () => {
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/table/') ? null : line(source, /<table[\s>]/)
			)
		).toEqual([]);
	});

	it('shows no tooltip of the browser: no native title anywhere', () => {
		// DESIGN.md, "Help and tooltips": every tooltip is the app's (`ui/tooltip`, `Tip`, `CutText`,
		// `TipGroup`).
		expect(offenders((source) => nativeTitles(source)[0] ?? null, { files: components })).toEqual(
			[]
		);
		// `PageHeader` shows its title as text; `Chip` hands every prop it does not know to its
		// element.
		expect(TITLED.has('PageHeader')).toBe(true);
		expect(TITLED.has('Chip')).toBe(false);
		expect(nativeTitles('<span title={name}>{name}</span>')).toEqual(['<span title>']);
		expect(nativeTitles('<li {title}></li>')).toEqual(['<li title>']);
		expect(nativeTitles('<Table.Cell title="x" />')).toEqual(['<Table.Cell title>']);
		expect(nativeTitles('<Chip title="x" /><PageHeader title="x" />')).toEqual(['<Chip title>']);
		expect(nativeTitles('<svelte:component this={Part} title="x" />')).toHaveLength(1);
		expect(nativeTitles('<svelte:head><title>Lekto</title></svelte:head>')).toEqual([]);
		expect(nativeTitles('<svg><title>Lekto</title></svg>')).toEqual(['<title>']);
		// Spread, it is as native: the object written in the markup or in the script.
		expect(nativeTitles('<span {...{ title: name }}>{name}</span>')).toEqual(['<span title>']);
		const hover = '<script>\n\tconst hover = $derived({ title: name });\n</script>\n\n';
		expect(nativeTitles(`${hover}<span {...hover}>{name}</span>`)).toEqual(['<span title>']);
		expect(nativeTitles(`${hover}<Chip {...hover} />`)).toEqual(['<Chip title>']);
		expect(nativeTitles(`${hover}<PageHeader {...hover} />`)).toEqual([]);
	});

	it('cuts off no text that ends at the right: its "…" would stand outside its box', () => {
		const both = classRule(
			({ core }, beside) =>
				/^(?:truncate|text-ellipsis|line-clamp-(?!none$).+)$/.test(core) &&
				sets(beside, /^text-(?:right|end)$/)
		);
		shows(
			both,
			['line-clamp-2 text-right text-sm', 'truncate sm:text-end'],
			['line-clamp-2 text-sm', 'text-right text-sm']
		);
		expect(offenders(both)).toEqual([]);
	});

	it('breaks a long word wherever a text wraps, by one rule for the whole app', () => {
		// "Typography", long words: a name somebody gives may be one word, wider than its box.
		expect(css).toMatch(/\n\tbody \{\s*overflow-wrap: break-word;\s*\}/);
		// A class of its own says the same again; one may break sooner (`wrap-anywhere`).
		const again = classRule(({ core }) => core === 'break-words' || core === 'wrap-normal');
		shows(again, ['text-sm break-words', 'sm:break-words'], ['text-sm wrap-anywhere', 'break-all']);
		expect(offenders(again)).toEqual([]);
	});

	it('puts a destructive action of a menu last, behind a line', () => {
		expect(
			offenders((source) => {
				for (const match of source.matchAll(/<DropdownMenu\.Item\s+variant="destructive"/g)) {
					const before = source.slice(0, match.index);
					const after = source.slice(match.index);
					const behindLine = /<DropdownMenu\.Separator \/>\s*(?:\{\/if\}\s*)?$/.test(before);
					const last = /^[\s\S]*?<\/DropdownMenu\.Item>\s*<\/DropdownMenu\.Content>/.test(after);
					if (!behindLine || !last) return match[0];
				}
				return null;
			})
		).toEqual([]);
	});

	it('opens a choice by searching through PickerShell, a sheet on a phone', () => {
		expect(
			offenders(
				(source) =>
					!source.includes('<Command.Root') ? null : line(source, /<Popover\.(?:Root|Content)\b/),
				{}
			)
		).toEqual([]);
	});

	it('asks what a change does in one window, ChangeDialog', () => {
		expect(
			offenders((source) => line(source, /\bm\.dryrun_title\(/), {
				except: ['/src/lib/components/ChangeDialog.svelte']
			})
		).toEqual([]);
	});

	it('sizes dialogs by their size, not by a width of their own', () => {
		const wide = elementRule(['Dialog.Content', 'AlertDialog.Content', 'FormDialog'], (classes) =>
			sets(classes, /^(?:(?:min|max)-)?w-(?!full$|none$)/)
		);
		for (const width of ['sm:max-w-3xl', 'w-[900px]', 'lg:min-w-120']) {
			expect(wide(`<FormDialog class="${width}">x</FormDialog>`, ''), width).not.toBeNull();
		}
		expect(wide('<Dialog.Content class="w-full max-w-none">x</Dialog.Content>', '')).toBeNull();
		expect(offenders(wide)).toEqual([]);
	});

	it('places every dialog by its top line, not by a place or a height of its own', () => {
		// DESIGN.md, "Dialogs, sheets, editors": the base components fix the top from `sm` on.
		const bases = [
			'/src/lib/components/ui/dialog/dialog-content.svelte',
			'/src/lib/components/ui/alert-dialog/alert-dialog-content.svelte'
		];
		const look = modules['/src/lib/components/ui/layer-look.ts'];
		expect(look).toContain('sm:top-(--dialog-top)');
		expect(look).toContain('sm:max-h-(--dialog-max-height)');
		for (const path of bases) expect(components[path]).toContain('DIALOG_PANEL');
		// What holds on a phone alone (`max-sm:`, `low:`) is the frame there.
		const own = elementRule(['Dialog.Content', 'AlertDialog.Content'], (classes) =>
			classes.some(
				({ core, variants }) =>
					/^-?(?:top|inset(?:-y)?|translate-y|max-h)-|\d[dls]?vh\b/.test(core) &&
					!variants.some((variant) => ['max-sm', 'low'].includes(variant))
			)
		);
		// A fixed height stops at the dialog's reach, not at the window's edge.
		const edge = classRule(/^h-\[min\(.*100dvh/);
		expect(
			offenders((source, path) =>
				bases.includes(path) ? null : (own(source, path) ?? edge(source, path))
			)
		).toEqual([]);
	});

	it('shows the eye only where a click shows a document in the Beam', () => {
		expect(offenders((source) => line(source, /icons\/scan-eye['"]/), { except: EYE })).toEqual([]);
	});

	it('opens a document directly only from a card of a list or from the Beam', () => {
		expect(
			offenders((source) => line(source, DOCUMENT_LINK), {
				except: [
					...DOCUMENT_LINKS,
					// The address itself, and the one of a document of the inbox, which leads to it.
					'/src/lib/addresses.ts',
					'/src/routes/(app)/inbox/[id]/+page.ts'
				]
			})
		).toEqual([]);
	});

	it('toggles chips on their own only where several or none may be chosen', () => {
		const toggled = (source: string) =>
			elementsOf(source, 'Chip', 'TagChip')
				.filter((node) => carries(node, 'pressed'))
				.map((node) => `<${node.name} pressed>`)[0] ?? null;
		expect(toggled('<Chip pressed={on} />')).not.toBeNull();
		expect(toggled('<TagChip {tag} {pressed} />')).not.toBeNull();
		expect(toggled('<Chip aria-pressed="true" />')).toBeNull();
		expect(offenders(toggled, { files: components, except: TOGGLE_CHIPS })).toEqual([]);
	});

	it('pages the contacts, the types and the fields, and sorts the first two in one menu', () => {
		// DESIGN.md, "Master data tabs": a page at a time through `MasterPages`; the tags whole.
		for (const panel of ['MasterDataList', 'FieldsPanel']) {
			expect(components[`/src/lib/components/${panel}.svelte`]).toContain('<MasterPages');
			// A contact's row, a type's and a field's line up as one: one component.
			expect(tags(components[`/src/lib/components/${panel}.svelte`], 'MasterItemRow')).toHaveLength(
				1
			);
		}
		expect(components['/src/lib/components/TagsPanel.svelte']).not.toContain('<MasterPages');
		expect(tags(components[MASTER_PAGE], 'SortMenu')).toHaveLength(1);
		expect(tags(components['/src/lib/components/MasterItemRow.svelte'], 'MasterRow')).toEqual([
			expect.stringMatching(/\scolumns\b/)
		]);
	});

	it('draws a type at the start of its row as TypeAvatar, round as a contact’s avatar', () => {
		// A tile around a type's icon is TypeAvatar's alone (DESIGN.md, "Master data tabs").
		const tile = classRule(
			({ core }, beside) => core === 'place-items-center' && sets(beside, /^rounded-/)
		);
		expect(components['/src/lib/components/MasterDataList.svelte']).toContain('<TypeAvatar');
		expect(
			offenders((source, path) => (source.includes('<TypeIcon') ? tile(source, path) : null), {
				except: ['/src/lib/components/TypeAvatar.svelte']
			})
		).toEqual([]);
	});

	it('shows a tile of the overview as its number and badges, two to a row on the phone', () => {
		// DESIGN.md, "Overview tiles": no line of detail under them.
		expect(
			offenders((source, path) =>
				/\/components\/overview\/\w+Tile\.svelte$/.test(path)
					? classRule(/^text-meta(?!\w)/)(source, path)
					: null
			)
		).toEqual([]);
		const page = components['/src/routes/(app)/+page.svelte'];
		expect(snippets(page, 'actions').join('')).toContain('PAGES.documents');
		// Two to a row on the phone, an odd last one across it, each tile the way there.
		expect(page).toContain("'grid grid-cols-2 ");
		expect(page).toContain('max-lg:[&>:last-child:nth-child(odd)]:col-span-2');
		const tile = components['/src/lib/components/overview/Tile.svelte'];
		expect(tile).toContain('max-sm:absolute max-sm:inset-0');
		expect(tile).toMatch(/<ChevronRight\b[^>]*\bsm:hidden/);
	});

	it('shows every master data tab as tabs, search, its filter row and its list', () => {
		const page = components[MASTER_PAGE];
		const at = (name: string) => page.indexOf(`<${name}`);
		expect(at('TabBar')).toBeGreaterThan(-1);
		expect(at('SearchField')).toBeGreaterThan(at('TabBar'));
		for (const panel of MASTER_PANELS) expect(at(panel)).toBeGreaterThan(at('SearchField'));
		// A panel starts with its filter row or its list: no text between the search and them.
		expect(
			MASTER_PANELS.flatMap((panel) => {
				const path = `/src/lib/components/${panel}.svelte`;
				const markup = components[path].split('</script>').at(-1)!;
				const list = Math.min(
					...['<PanelState', '<Card.Root', '<Table.Root'].map((tag) => {
						const index = markup.indexOf(tag);
						return index === -1 ? Infinity : index;
					})
				);
				const text = markup.search(/<p[\s>]/);
				return text !== -1 && text < list ? [path] : [];
			})
		).toEqual([]);
	});

	it('builds tooltips with `Tip` and `TipGroup`: one at a time, none on a returned focus, and none before it is wanted', () => {
		expect(
			offenders((source, path) =>
				path.startsWith('/src/lib/components/ui/tooltip/')
					? null
					: line(source, /\bTooltip\b[^;]*from 'bits-ui'/)
			)
		).toEqual([]);
		// The box comes with the pointer or a focus; the pages have hundreds of buttons.
		expect(
			offenders((source) => line(source, /from '[^']*\/ui\/tooltip\//), {
				except: ['Tip', 'TipGroup', 'TipOption'].map((name) => `/src/lib/components/${name}.svelte`)
			})
		).toEqual([]);
	});

	it('draws icon buttons with IconButton (a label, a tooltip, no round shape)', () => {
		expect(
			offenders(
				(source, path) =>
					path.includes('/components/ui/')
						? null
						: // Also a trigger or link drawn by `buttonVariants` with an icon size.
							(tags(source, 'Button').find((tag) => /\ssize=(?:"icon|\{[^}]*'icon)/.test(tag)) ??
							line(source, /buttonVariants\(\{[^}]*\bsize:[^,}]*'icon/)),
				{ except: ['/src/lib/components/IconButton.svelte'] }
			)
		).toEqual([]);
	});

	it('shows the jobs first on the page "System", the maintenance as their dialog for who manages the system', () => {
		// DESIGN.md, "System page".
		expect(modules['/src/lib/system.ts']).toMatch(
			/SYSTEM_TABS = \[\s*'jobs',\s*'automation',\s*'classifier',\s*'search',\s*'intake',\s*'configuration'\s*\]/
		);
		expect(components['/src/lib/components/system/JobsTab.svelte']).toMatch(
			/\{#if session\.may\('manage:system'\)\}\s*<MaintenanceDialog\b/
		);
		expect(Object.keys(components).some((path) => path.endsWith('/MaintenanceTab.svelte'))).toBe(
			false
		);
	});

	it('keeps fields in the order the API lists them, never sorts them again', () => {
		const sorted = /fields?\w*\]?\)?\??\.(?:sort|toSorted)\(/i;
		// The list of what is assigned (a type's fields) sorts by the place among the candidates.
		const byName = /\.(?:sort|toSorted)\(.*localeCompare/;
		expect(
			byName.test('[...assigned].sort((a, b) => nameOf(a.id).localeCompare(nameOf(b.id)))')
		).toBe(true);
		expect(line(components['/src/lib/components/AssignmentList.svelte'], byName)).toBeNull();
		expect(offenders((source) => line(source, sorted))).toEqual([]);
	});

	it('gives the Beam no shadow, which Safari paints black at another zoom', () => {
		const beam = components['/src/lib/components/Beam.svelte'];
		const sheets = elementsOf(beam, 'Sheet.Content');
		expect(sheets.length).toBeGreaterThan(0);
		for (const sheet of sheets)
			expect(classesOf(sheet, beam).map(({ written }) => written)).toContain('shadow-none');
	});

	it('searches in SearchField only, as high as every field', () => {
		// The header, the documents page, pickers and lists alike (DESIGN.md, "Fields"): one look,
		// one height.
		expect(
			offenders((source) => (/\stype="search"/.test(source) ? 'type="search"' : null), {
				except: ['/src/lib/components/SearchField.svelte']
			})
		).toEqual([]);
		const field = components['/src/lib/components/SearchField.svelte'];
		expect(field).toMatch(/size === 'sm' \? 'h-9\b[^']*' : cn\(FIELD_HEIGHT\b/);
	});

	it('keeps a label with help as high as one without', () => {
		const hint = components['/src/lib/components/InfoHint.svelte'];
		expect(hint).toMatch(/<span class="-my-1 flex">\s*<InfoTip\b[^>]*size="sm"/);
	});

	it('puts the help of a title into its info button, never into a line beside or under it', () => {
		// A muted hint (a message `…_hint`, `…_info`, `…_note`) right after a SectionTitle or the
		// div holding it alone; a state ("no archive yet") may stand there.
		const found = offenders((source) => {
			const match =
				/<\/SectionTitle\s*>\s*(?:<\/div>\s*)?<(?:span|p)\b[^>]*text-muted-foreground[^>]*>\s*\{[^}]*\bm\.\w+_(?:hint|info|note)(?:_\w+)?\(\)/.exec(
					source
				);
			return match ? match[0].split('\n').at(-1)!.trim() : null;
		});
		expect(found).toEqual([]);
	});

	it('keeps the line under a field short; what explains goes into the HintLabel', () => {
		const own = (text: string) => text.replace(/\{[^}]*\}/g, '').trim().length;
		const found = offenders((source) => {
			for (const match of source.matchAll(/<Field\.Description\b[^>]*>\s*([^<]*)/g)) {
				const key = /^\{m\.(\w+)\(/.exec(match[1])?.[1];
				if (key === undefined) return `${match[0]} (not a message)`;
				const texts = [de, en].map((messages) => (messages as Record<string, string>)[key]);
				if (texts.some((text) => own(text) > 60)) return `${key} (over 60 characters)`;
			}
			return null;
		});
		expect(found).toEqual([]);
	});

	it('keeps the line of a switch row as short, each text it may say', () => {
		const long = offenders((source) => {
			for (const tag of tags(source, 'SwitchRow')) {
				// One whose label says it all has none.
				if (!/\bline\b/.test(tag)) continue;
				const line = /\bline=\{([\s\S]*?)\}\s*(?:\w[\w:-]*=|\/?>)/.exec(tag)?.[1] ?? '';
				const keys = [...line.matchAll(/\bm\.(\w+)\(/g)].map((match) => match[1]);
				// The operations of a role have their lines in a table.
				if (line.startsWith('OPERATION_LINE['))
					keys.push(...OPERATIONS.map((each) => `role_op_${each.replace('manage:', '')}_line`));
				if (keys.length === 0) return `${tag.split('\n')[0]} (no message as its line)`;
				for (const key of keys) {
					const texts = [de, en].map((messages) => (messages as Record<string, string>)[key]);
					if (texts.some((text) => text.length > 60)) return `${key} (over 60 characters)`;
				}
			}
			return null;
		});
		expect(long).toEqual([]);
	});

	it("shows a document's pages one way, in the document view and the Beam alike", () => {
		// The Beam shows the parts of an edit, before they are stored, as page images too.
		const beam = '/src/lib/components/Beam.svelte';
		expect(
			offenders(
				(source, path) =>
					line(source, path === beam ? /<PdfViewer\b/ : /<(PdfViewer|PageImages)\b/),
				{ except: ['/src/lib/components/document/DocumentPages.svelte'] }
			)
		).toEqual([]);
	});

	it('chooses a topic as a value one way, the tag picker with one choice', () => {
		expect(
			offenders((source) => {
				for (const [element] of source.matchAll(
					/<(?:TagPicker|SearchSelect|Select)\b[\s\S]*?\/>/g
				)) {
					// A select of anything about topics: its label, its options or the variables
					// that hold them name the topic.
					const topic = element.startsWith('<TagPicker')
						? /scope="topic"/.test(element)
						: /topic/i.test(element);
					const one = element.startsWith('<TagPicker') && /\bsingle\b/.test(element);
					// The topics a contact enables are several, chosen in the master data.
					const several = /title=\{m\.master_topics\(\)\}/.test(element);
					if (topic && !one && !several) return element.split('\n')[0];
				}
				return null;
			})
		).toEqual([]);
	});

	it('lets a name take its whole row only in a ListRow', () => {
		// A card in a column of cards (DESIGN.md, "Lists"). The access tokens are rows inside one
		// card, with an arrow and no controls of their own.
		const whole = classRule(
			({ core, variants }) => core === 'inset-0' && variants.includes('after')
		);
		shows(
			whole,
			['truncate after:absolute after:inset-0', 'sm:after:inset-0'],
			['fixed inset-0', 'after:absolute after:inset-x-0']
		);
		expect(
			offenders(whole, {
				except: ['/src/lib/components/ListRow.svelte', '/src/lib/components/TokensCard.svelte']
			})
		).toEqual([]);
	});

	it('describes a switch only in a SwitchRow', () => {
		// A switch with a line that says what it does is a row of its own (DESIGN.md, "Fields"): its
		// label, the line, the info button, the switch at the end.
		expect(
			offenders(
				(source) => tags(source, 'Switch').find((tag) => /aria-describedby/.test(tag)) ?? null,
				{ except: ['/src/lib/components/SwitchRow.svelte'] }
			)
		).toEqual([]);
	});

	it('names the Enter key of the keyboard of a phone wherever one types into a line', () => {
		const natives = ['input', 'CommandPrimitive.Input'];
		const unnamed = (source: string) => {
			const node = elementsOf(source, ...natives).find((node) => {
				const tag = tagOf(node, source);
				return (
					!/\s(?:type="(?:file|checkbox|radio|color|hidden)"|readonly|\{type\})/.test(tag) &&
					!/\senterkeyhint=/.test(tag)
				);
			});
			return node ? tagOf(node, source) : null;
		};
		expect(unnamed('<input bind:value />')).not.toBeNull();
		expect(unnamed('<input type="file" /><input enterkeyhint="done" />')).toBeNull();
		expect(offenders(unnamed, { files: components })).toEqual([]);
		expect(components['/src/lib/components/ui/input/input.svelte']).toContain(
			'enterkeyhint="done"'
		);
	});

	it('keeps every field at one height, lower only in the editor of a lens', () => {
		const fields = ['Select', 'Input', 'SearchSelect', 'DateInput', 'Textarea', 'SearchField'];
		/** The first field of a height of its own, but for `allowed`. */
		const odd = (source: string, allowed?: string) => {
			// A raw field with a type of its own; a file, a search or a hidden one is no field of
			// a form, and the draft of ChipInput (no type) is a chip.
			const raw = elementsOf(source, 'input').filter((node) =>
				/\stype="(?!file|search|hidden)/.test(tagOf(node, source))
			);
			for (const node of [...elementsOf(source, ...fields), ...raw]) {
				const own = classesOf(node, source).find(
					({ core }) =>
						/^(?:h|size)-/.test(core) &&
						core !== allowed &&
						// A raw field takes the one height by hand; a component field has it already.
						!(core === 'h-11' && node.name === 'input')
				);
				if (own) return `${own.written} at ${tagOf(node, source)}`;
			}
			return null;
		};
		for (const own of ['h-9', 'sm:h-8', 'h-[30px]', 'size-8']) {
			expect(odd(`<Input class="w-full ${own}" />`), own).not.toBeNull();
		}
		expect(odd("<Select class={cn('h-9', wide)}>x</Select>")).not.toBeNull();
		expect(odd('<Input class="min-h-11" /><input type="text" class="h-11" />')).toBeNull();
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : odd(source)), {
				files: components,
				except: [...EXCEPTIONS.fieldHeight, LENS_EDITOR]
			})
		).toEqual([]);
		expect(odd(components[LENS_EDITOR], 'h-9')).toBeNull();
	});

	it('draws a box of tone only as an Alert', () => {
		// A hint with a tone, its radius and its padding: `ui/alert` (DESIGN.md, "Alerts"); the
		// yellow card of what waits for an answer is `Card tone="open"` ("Cards"). Every string
		// of classes counts, also one inside an expression, and padding on all sides at once.
		const toned = classRule(
			(own, beside) => box(own, beside) && sets(beside, /^bg-(?:lane-yellow|lane-red|note)(?!\w)/)
		);
		shows(
			toned,
			['rounded-2xl border bg-lane-yellow/25 p-4', 'rounded-lg bg-note px-3 sm:py-2'],
			['rounded-full bg-lane-yellow px-2 py-1', 'rounded-lg bg-card p-4']
		);
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : toned(source, path)))
		).toEqual([]);
	});

	// An inline style in markup: `style="…"`, `style={…}` and Svelte's `style:width={…}`.
	const INLINE_STYLE = /\sstyle(?:=["{]|:[-\w]+)/;
	// A colour as a value: hex (three digits only as a whole string or in a class), or a function.
	const COLOUR_VALUE =
		/#(?:[0-9a-f]{8}|[0-9a-f]{6})\b|['"[]#[0-9a-f]{3}['"\]]|\b(?:rgba?|hsla?|oklch|oklab)\(/i;

	it('makes a badge a button only for the title pattern of a rule', () => {
		// "Badges": a badge shows a state and is never a button, with this one exception.
		const inside = /<Badge\b[^>]*>(?:(?!<\/Badge\b)[\s\S])*?<(?:button|a)\b/;
		expect(
			offenders((source) => inside.exec(source)?.[0] ?? null, {
				except: ['/src/lib/components/rules/TitlePatternBadge.svelte']
			})
		).toEqual([]);
		expect(inside.test('<Badge variant="note"><button type="button">x</button></Badge>')).toBe(
			true
		);
		expect(inside.test('<Badge>a</Badge> <button type="button">x</button>')).toBe(false);
	});

	it('hands a message the number it counts with through formatNumber', () => {
		// "Formats": numbers follow the language ("12.345 Mails"); the call formats:
		// `count: formatNumber(n)`, never the number, a shorthand or `String(n)`. A quoted text is a
		// sample.
		const counted = new Set([
			'count',
			'total',
			'done',
			'least',
			'most',
			'min',
			'max',
			'seconds',
			'mails',
			'share',
			'read',
			'set',
			'suggested',
			'matched',
			'minutes'
		]);
		/** The end of the bracket that opens before `from`, and the commas at its top level. */
		const walk = (source: string, from: number) => {
			const commas: number[] = [];
			let depth = 1;
			let quote = '';
			let at = from;
			for (; at < source.length && depth > 0; at++) {
				const char = source[at];
				if (quote) {
					if (char === '\\') at++;
					else if (char === quote) quote = '';
				} else if (char === "'" || char === '"' || char === '`') quote = char;
				else if ('([{'.includes(char)) depth++;
				else if (')]}'.includes(char)) depth--;
				else if (char === ',' && depth === 1) commas.push(at);
			}
			return { end: at - 1, commas };
		};
		const raw = (source: string): string | null => {
			for (const call of source.matchAll(/\bm\.(\w+)\(\s*\{/g)) {
				const start = call.index + call[0].length;
				const { end, commas } = walk(source, start);
				const cuts = [start - 1, ...commas, end];
				for (let index = 0; index < cuts.length - 1; index++) {
					const part = source.slice(cuts[index] + 1, cuts[index + 1]);
					const [, key, colon, value = ''] = /^\s*(\w+)(\s*:\s*)?([\s\S]*)$/.exec(part) ?? [];
					if (!counted.has(key)) continue;
					if (!colon || !/^(?:formatNumber\(|['"`])/.test(value.trim()))
						return `m.${call[1]}: ${part.trim()}`;
				}
			}
			return null;
		};
		expect(raw('m.mails({ count: mails.length })')).toBe('m.mails: count: mails.length');
		expect(raw('m.mails({ name, count })')).toBe('m.mails: count');
		expect(raw('m.mails({ count: String(found) })')).toBe('m.mails: count: String(found)');
		expect(raw('m.mails({ count: formatNumber(pick(a, b)), name: a })')).toBeNull();
		expect(offenders(raw, { except: ['/src/routes/(app)/dev/components/+page.svelte'] })).toEqual(
			[]
		);
	});

	it('leaves the checking of a form to the API, not to the browser', () => {
		// Every form says `novalidate`, also one without a field the browser would check yet, and the
		// API's reason shows.
		const unchecked = (source: string) =>
			nodesOf(
				treeOf(source).fragment,
				(node) =>
					node.type === 'RegularElement' && node.name === 'form' && !carries(node, 'novalidate')
			).map(() => '<form> without novalidate');
		expect(offenders((source) => unchecked(source)[0] ?? null, { files: components })).toEqual([]);
		expect(unchecked('<form onsubmit={go}>\n<input required /></form>')).toHaveLength(1);
		expect(unchecked('<form\n\tonsubmit={go}\n\tnovalidate\n></form>')).toEqual([]);
	});

	it('names every list of a picker, which its search field controls', () => {
		// `ui/command` links the search to its list; each list says what it offers.
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/')
					? null
					: (tags(source, 'Command.List').find((tag) => !/\saria-label=/.test(tag)) ?? null)
			)
		).toEqual([]);
		expect(components['/src/lib/components/ui/command/command-input.svelte']).toMatch(
			/aria-controls=\{list\}/
		);
		expect(components['/src/lib/components/Select.svelte']).toMatch(/aria-controls=\{listId\}/);
	});

	it('keeps state and focus visible in a contrast theme, by edges and outlines', () => {
		// "Principles" 4, with `forced-colors` (a contrast theme of the system): what tells a state
		// by its ground alone has an edge, also a transparent one, and what shows the focus by a
		// ring keeps the outline for that theme (`outline-hidden`, never `outline-none`).
		const knob = components['/src/lib/components/ui/switch/switch.svelte'];
		expect(knob).toMatch(/block rounded-full border border-transparent bg-background/);
		const box = components['/src/lib/components/ui/choice/choice-box.svelte'];
		expect(box).toMatch(/checked:before:border-3 checked:before:border-primary-foreground/);
		expect(box).not.toMatch(/checked:before:bg-primary-foreground/);
		expect(components['/src/lib/components/Segmented.svelte']).toMatch(
			/data-pill[\s\S]*?rounded-full border border-transparent bg-card/
		);
		for (const path of [
			'/src/lib/components/ui/switch/switch.svelte',
			'/src/lib/components/ui/choice/choice-box.svelte'
		]) {
			expect(components[path]).toContain('focus-visible:outline-hidden');
			expect(classRule(/^outline-none$/)(components[path], path)).toBeNull();
		}
		// The account's button in the header.
		expect(components['/src/lib/components/AppShell.svelte']).toMatch(
			/rounded-full bg-primary[^"]*focus-visible:ring-3[^"]*focus-visible:outline-hidden/
		);
	});

	it('asks in one place whether a script may move things', () => {
		// "Motion": who asked for less motion gets a place at once. A scroll that code starts
		// takes its behavior from `lib/motion.ts`; nobody writes `smooth` or asks the system.
		const own = /behavior:\s*'smooth'|\? 'smooth'|prefers-reduced-motion/;
		expect(own.test("el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })")).toBe(true);
		expect(own.test('window.scrollTo({ top: 0, behavior: scrollBehavior() })')).toBe(false);
		expect(offenders((source) => line(source, own), { except: ['/src/lib/motion.ts'] })).toEqual(
			[]
		);
	});

	it('writes a moment through formatMoment', () => {
		// "Formats": one way each. Nobody builds a date with a time of their own.
		expect(
			offenders((source) => line(source, /\btimeStyle\b/), { except: ['/src/lib/i18n.ts'] })
		).toEqual([]);
	});

	it('writes a percent through formatPercent', () => {
		// "Formats": one way each. A percent is "87 %" in German, "87%" in English, never typed
		// as `${…} %`.
		const own = /\$\{[^}]*\} %/;
		expect(offenders((source) => line(source, own))).toEqual([]);
	});

	it('writes a list through formatList', () => {
		// "Formats": one way each. A list of names is "A, B und C" in the user's language. The texts
		// of the filing name people, those of the filters values and groups: no list of them joined
		// by hand.
		const listing =
			/\/(?:filing|filters|filter-[\w-]+|suggestions|period-label)\.ts$|\/(?:Filter\w+|ActiveFilters|ChosenFilterChip|PeriodFacet)\.svelte$/;
		const named = Object.entries(product).filter(([path]) => listing.test(path));
		expect(named.map(([path]) => path)).toContain('/src/lib/components/FilterPanel.svelte');
		expect(named.map(([path]) => path)).toContain('/src/lib/filing.ts');
		expect(
			named.filter(([, source]) => /\.join\(', '\)/.test(source)).map(([path]) => path)
		).toEqual([]);
	});

	it('loads a part of the app only where someone hears that it did not arrive', () => {
		// "App": the code loaded on demand comes through `OnDemand` or `loadPart`. An icon that does
		// not arrive has a stand-in (`lib/icons/load.ts`).
		const bare = (source: string) => {
			const code = source.replace(/\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|^\s*\/\/.*$/gm, '');
			for (const { 0: call, index: at } of code.matchAll(/\bimport\(\s*'[^']*'\s*\)/g)) {
				const before = code.slice(0, at).replace(/\s+/g, ' ');
				const type = /\btypeof $/.test(before) || /^\.[A-Z]/.test(code.slice(at + call.length));
				const heard = /(?:\bload=\{\(\) => |\bloadPart\(\(\) => ?(?:Promise\.all\( ?\[ ?)?)$/;
				if (!type && !heard.test(before)) return call;
			}
			return null;
		};
		expect(bare("const panel = () => import('./Panel.svelte');")).not.toBeNull();
		expect(bare("{#await import('./Panel.svelte') then { default: Panel }}")).not.toBeNull();
		expect(bare("<OnDemand load={() => import('./Panel.svelte')} {wanted} />")).toBeNull();
		expect(bare("await loadPart(() => import('./library.ts'))")).toBeNull();
		expect(bare("beam?: import('#lib/beam.svelte.ts').BeamState;")).toBeNull();
		expect(offenders((source) => bare(source), { except: ['/src/lib/icons/load.ts'] })).toEqual([]);
	});

	it('takes no part that opens later with the first picture of a page', () => {
		// "App", "Parts loaded on demand": each is imported where it is wanted, and by no page as it
		// stands, neither itself nor through another module. `/dev/components` shows them all.
		const PARTS = [
			'Beam',
			'BulkSkipped',
			'FilterConditions',
			'IconPickerPanel',
			'LensEditor',
			'MasterDataDialogHost',
			'ShortcutsDialog',
			'document/PageEditor',
			'presets/PresetImportDialog',
			'system/AutomationTab',
			'system/ClassifierTab'
		].map((name) => `/src/lib/components/${name}.svelte`);
		// The dialogs in `MasterDataDialogHost`.
		const DIALOGS = ['FieldDialog', 'MasterDataDialog'].map(
			(name) => `/src/lib/components/${name}.svelte`
		);
		const found = (from: string, pattern: RegExp) => {
			const code = product[from].replace(/\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|^\s*\/\/.*$/gm, '');
			return [...code.matchAll(pattern)].map(([, name]) =>
				name.startsWith('#') ? `/src/${name.slice(1)}` : new URL(name, `file://${from}`).pathname
			);
		};
		const later = Object.keys(components).flatMap((path) =>
			found(path, /\bload=\{\(\) => import\(\s*'([^']+)'\s*\)/g)
		);
		expect([...new Set(later)].sort()).toEqual(PARTS);

		const direct = new Map(
			Object.keys(product).map((path) => [
				path,
				found(path, /^\s*(?:import|export)\s+(?!type\b)(?:[^;'"]*?\bfrom\s+)?'([#.][^']+)'/gm)
			])
		);
		const taken = (path: string, all = new Set<string>()) => {
			if (!all.has(path)) {
				all.add(path);
				for (const next of direct.get(path) ?? []) taken(next, all);
			}
			return all;
		};
		const pages = Object.keys(components).filter((path) =>
			/\/\+(?:page|layout)\.svelte$/.test(path)
		);
		const early = pages
			.filter((page) => !page.includes('/dev/'))
			.flatMap((page) => {
				const all = taken(page);
				return [...PARTS, ...DIALOGS].filter((part) => all.has(part)).map((part) => [page, part]);
			});
		expect(early).toEqual([]);
		// It looks through a page's modules: each stands on the shell's building blocks.
		expect(taken('/src/routes/(app)/documents/+page.svelte').size).toBeGreaterThan(200);
	});

	it('keeps what was read before under the problem of a failed reload', () => {
		// "States": `PanelState` puts the problem above it. A branch beside `LoadProblem` takes it
		// away, unless its condition says that nothing is read (`&& !…`), or it only says "Lädt".
		const hides = (source: string) => {
			const problems = (tree: unknown) =>
				nodesOf(tree, (node) => node.type === 'Component' && node.name === 'LoadProblem', [
					'IfBlock'
				]);
			const SHOWN = ['Component', 'RegularElement', 'RenderTag'];
			const shows = (tree: unknown) =>
				nodesOf(tree, ({ type = '', name }) => SHOWN.includes(type) && name !== 'Loading').length >
				0;
			for (const block of nodesOf(treeOf(source).fragment, (node) => node.type === 'IfBlock')) {
				const { start, end } = block.test as { start: number; end: number };
				const condition = source.slice(start, end);
				if (!/problem|error/i.test(condition) || /&& !/.test(condition)) continue;
				if (block.alternate && problems(block.consequent).length > 0 && shows(block.alternate))
					return `{#if ${condition}}`;
			}
			return null;
		};
		const page = (condition: string, other: string) =>
			`{#if ${condition}}<div><LoadProblem {problem} /></div>${other}{/if}`;
		expect(hides(page('problem', '{:else if !rows}<Loading />{:else}<Rows />'))).not.toBeNull();
		expect(hides(page('problem', '{:else if !rows}<Loading />'))).toBeNull();
		expect(hides(page('list.error && !list.loaded', '{:else}<Rows />'))).toBeNull();
		expect(hides(page('problem', ''))).toBeNull();
		expect(
			offenders((source) => hides(source), {
				files: components,
				except: [
					// What was read before is another document, another page or another file.
					'/src/lib/components/Beam.svelte',
					'/src/lib/components/PageViewer.svelte',
					'/src/lib/components/presets/PresetExportDialog.svelte',
					'/src/routes/(app)/documents/+page.svelte',
					// Its problem is only one with the first load, or says that the document is gone.
					'/src/routes/(app)/documents/[id]/+page.svelte',
					// Beside the problem of the next page: the button for it.
					'/src/lib/components/LoadMore.svelte'
				]
			})
		).toEqual([]);
	});

	it('reads and writes the state of a history entry as that of its user', () => {
		// "No plain data in addresses": `entryState()` gives what an entry holds to the user it was
		// kept for, `ownState` writes whose it is.
		const bare = (source: string) => {
			const code = source.replace(/\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|^\s*\/\/.*$/gm, '');
			const read = line(code, /\bpage\.state\b|\{[^}]*\bstate\b[^}]*\} = page\b/);
			const kept = code.includes('persistState: true') && !/\bownState\(/.test(code);
			return read ?? (kept ? 'persistState: true' : null);
		};
		expect(bare('const words = page.state.words;')).not.toBeNull();
		expect(bare('goto(url, { state: { words }, persistState: true })')).not.toBeNull();
		expect(bare('goto(url, { state: ownState({ words }), persistState: true })')).toBeNull();
		expect(bare('// the words of the entry (`page.state.words`)')).toBeNull();
		expect(offenders((source) => bare(source), { except: ['/src/lib/entry-state.ts'] })).toEqual(
			[]
		);
	});

	it('names the tab by the kind of a thing until its name is loaded, not by its list', () => {
		// "Page frame": it is what a screen reader hears first of a page.
		const asList = (source: string) =>
			/<title\b[^<]*(?:\?\?|:)\s*m\.nav_\w+/.test(source)
				? 'a title that falls back on a list'
				: null;
		expect(asList('<title>{rule?.name ?? m.nav_rules()} · {m.app_name()}</title>')).not.toBeNull();
		expect(asList('<title\n>{rule ? rule.name : m.nav_rules()}</title>')).not.toBeNull();
		expect(asList('<title>{rule?.name ?? m.rule_generic()} · {m.app_name()}</title>')).toBeNull();
		expect(asList('<title>{LABELS[tab]()} · {m.nav_system()} · {m.app_name()}</title>')).toBeNull();
		expect(offenders(asList, { files: components })).toEqual([]);
	});

	it('names every popover, as every dialog', () => {
		// "Dialogs": bits-ui makes a popover a `dialog`; one without a name is announced as nothing.
		const nameless = (source: string) =>
			elementsOf(source, 'Popover.Content', 'DatePicker.Content').some(
				(node) => !carries(node, 'aria-label') && !carries(node, 'aria-labelledby')
			)
				? 'a popover without `aria-label` or `aria-labelledby`'
				: null;
		expect(nameless('<Popover.Content class="p-0">x</Popover.Content>')).not.toBeNull();
		expect(nameless('<Popover.Content aria-label={title}>x</Popover.Content>')).toBeNull();
		expect(nameless('<DatePicker.Content aria-labelledby="id">x</DatePicker.Content>')).toBeNull();
		expect(offenders(nameless, { files: components })).toEqual([]);
	});

	it('holds a button that is disabled while it has the focus', () => {
		// "Focus": `disabled` on the element itself takes the focus from it; `disabledWhen` holds it.
		// Nor does it stand beside that, not even as undefined (`withoutDisabled`).
		const drops = (source: string) =>
			elementsOf(source, 'button', 'select').some((node) => carries(node, 'disabled'))
				? '`disabled` on a button or select instead of `disabledWhen`'
				: null;
		for (const sample of [
			'<button disabled={busy}></button>',
			'<button {disabled}></button>',
			'<select disabled></select>',
			'<button {...props} disabled={undefined} {@attach disabledWhen(disabled)}></button>'
		]) {
			expect(drops(sample), sample).not.toBeNull();
		}
		for (const sample of [
			'<button {@attach disabledWhen(busy)}></button>',
			'<button {...withoutDisabled(props)} {@attach disabledWhen(disabled)}></button>',
			'<Button disabled={busy} />',
			'<fieldset disabled={busy}></fieldset>'
		]) {
			expect(drops(sample), sample).toBeNull();
		}
		expect(offenders(drops, { files: components })).toEqual([]);
	});

	it('takes the keys of every shortcut from the registry', () => {
		// "Keyboard shortcuts": a handler asks `isShortcut` or `isNamedShortcut` for a shortcut of
		// `lib/shortcuts.ts`, which knows all its keys, and compares no key itself, so the dialog
		// lists every key that acts and the switch turns it off. Widgets with keys of their own
		// stand in `OWN_KEYS`.
		const own = (source: string) =>
			OWN_KEY.map((rule) => line(source, rule)).find((hit) => hit !== null) ?? null;
		for (const sample of [
			"if (event.key === 'n' && steps.next) {",
			"if (event.key.toLowerCase() !== 'b') return;",
			"const EDIT = 'w'; if (!isShortcut(event, EDIT)) return;",
			"isNamedShortcut(event, 'escape')",
			'if (KEYS.has(event.key)) {',
			'isShortcut(event, SHORTCUTS.documentEdit.keys[0][0])'
		]) {
			expect(own(sample), sample).not.toBeNull();
		}
		for (const sample of [
			'isShortcut(event, SHORTCUTS.documentEdit)',
			'isShortcut(event, SHORTCUTS[name], input)',
			'shortcutWay(event, SHORTCUTS.inboxTabs)',
			"group.key === 'suggested'"
		]) {
			expect(own(sample), sample).toBeNull();
		}
		expect(
			offenders((source, path) => (path === '/src/lib/shortcuts.ts' ? null : own(source)), {
				except: OWN_KEYS.keys()
			})
		).toEqual([]);
	});

	it('shows in the living style guide every component DESIGN.md names', () => {
		// "Living style guide": `/dev/components` shows every component; one DESIGN.md names in
		// backticks and that has its file in `lib/components` is imported there, or listed.
		// A name stands bare or with its folder (`document/HiddenBanner`).
		const named = new Set(
			[...design.matchAll(/`(?:[a-z]+\/)?([A-Z][A-Za-z]+)`/g)].map(([, name]) => name)
		);
		const files = new Set(
			Object.keys(components)
				.filter(
					(path) => path.startsWith('/src/lib/components/') && !path.includes('/components/ui/')
				)
				.map((path) => path.slice(path.lastIndexOf('/') + 1, -'.svelte'.length))
		);
		const page = components['/src/routes/(app)/dev/components/+page.svelte'];
		const shown = new Set(
			[...page.matchAll(/import (\w+) from '#lib\/components\/[^']+\.svelte'/g)].map(
				([, name]) => name
			)
		);
		const missing = [...named].filter((name) => files.has(name) && !shown.has(name)).sort();
		expect(missing).toEqual(NOT_IN_STYLE_GUIDE);
		// The primitive that fills as a run goes on stands there too.
		expect(page).toMatch(/<Progress\b/);
	});

	it('lists every component once in COMPONENTS.md, each with a section of DESIGN.md', () => {
		// COMPONENTS.md: one line per component below `lib/components` (a primitive of `ui/` per
		// folder), named by its path without `.svelte`; no line without its component. Why:
		// `.knowledge/architecture/lekto-reasons-web-tests-visual.md`.
		const rows = [...index.matchAll(/^\| `([\w/-]+)` +\|.*\|$/gm)].map(([row, name]) => ({
			name,
			row
		}));
		const listed = rows.map(({ name }) => name);
		// Every row of a table is such a line, so that none escapes the checks below.
		const tableRows = index.split('\n').filter((text) => /^\|(?! *(?:Component|-))/.test(text));
		expect(tableRows.length).toBe(rows.length);
		const files = new Set(
			Object.keys(components)
				.filter((path) => path.startsWith('/src/lib/components/'))
				.map((path) => path.slice('/src/lib/components/'.length, -'.svelte'.length))
				.map((name) => (name.startsWith('ui/') ? name.split('/').slice(0, 2).join('/') : name))
		);
		expect(listed.filter((name, at) => listed.indexOf(name) !== at)).toEqual([]);
		expect([...files].filter((name) => !listed.includes(name)).sort()).toEqual([]);
		expect(listed.filter((name) => !files.has(name))).toEqual([]);
		// Each line names the section of DESIGN.md that says how its component looks.
		const sections = new Set(
			[...design.matchAll(/^#{2,3} (.+)$/gm)].map(([, heading]) => slug(heading))
		);
		expect(
			rows
				.filter(({ row }) => {
					const links = [...row.matchAll(/\]\(DESIGN\.md#([\w-]+)\)/g)];
					return links.length === 0 || links.some(([, anchor]) => !sections.has(anchor));
				})
				.map(({ name }) => name)
		).toEqual([]);
	});

	it('closes no dialog by a link in it: leaving the page does, and asks about what is typed', () => {
		// "Saving and leaving": a dialog that is closed before the page is left holds nothing to ask
		// about. The two below hold nothing one types, and stand over the page they lead to.
		const closing = (source: string) =>
			[...tags(source, 'a'), ...tags(source, 'Button')].find(
				(tag) => /\bhref=/.test(tag) && /\bopen = false/.test(tag)
			) ?? null;
		expect(closing('<a href="/ui" onclick={() => (open = false)}>')).not.toBeNull();
		expect(
			offenders(closing, {
				except: [
					'/src/lib/components/ShortcutsDialog.svelte',
					'/src/lib/components/UploadDialog.svelte'
				]
			})
		).toEqual([]);
	});

	it('says on every detail page that its address names nothing, without a retry', () => {
		// "States": not found is a `LoadProblem` with the way back, in the page's words. A page below
		// a parameter loads through `describeLoad` (the rule pages through `RuleLoader`, those of a
		// channel rule and the dry run of a document rule in their component, the pages of a
		// folder, of a mailbox and of a webhook through `ChannelPage`, the webhook's editor through
		// its `ChannelLoader`).
		const through =
			/\bdescribeLoad\(|\bnew RuleLoader\b|\bnew Channel(?:Page|Loader)\b|<(?:ChannelRule(?:Page|Detail|Apply)|RuleApply)\b/;
		expect(
			offenders(
				(source, path) =>
					!/^\/src\/routes\/.*\[[^\]]+\].*\/\+page\.svelte$/.test(path) || through.test(source)
						? null
						: 'loads by itself',
				{ files: components }
			)
		).toEqual([]);
		for (const name of ['ChannelRulePage', 'ChannelRuleDetail', 'ChannelRuleApply', 'RuleApply']) {
			expect(components[`/src/lib/components/rules/${name}.svelte`]).toMatch(/\bnew RuleLoader\b/);
		}
		expect(modules['/src/lib/channel-page.svelte.ts']).toMatch(/\bdescribeLoad\(/);
		// And no retry beside it that ignores what the loader found.
		expect(offenders((source) => line(source, /onretry=\{\(\) => loader\.retry\(\)\}/))).toEqual(
			[]
		);
	});

	it('keeps no part of a primitive that nobody uses', () => {
		// DESIGN.md, "Living style guide": what `ui/` offers is in use and shown there. A part is
		// what an `index.ts` exports under its names; it counts as used when a file reaches one
		// of them, through the namespace (`Card.Title`) or by name (`{ Button }`).
		const names = (block: string) =>
			block
				.split(',')
				.map((part) => part.replace(/\/\/.*/, '').trim())
				.filter((part) => part && !part.startsWith('type '))
				.map((part) => /^(\w+)(?: as (\w+))?$/.exec(part))
				.filter((hit) => hit !== null)
				.map((hit) => ({ part: hit[1], name: hit[2] ?? hit[1] }));
		const unused = Object.entries(modules)
			.filter(([path]) => /^\/src\/lib\/components\/ui\/[^/]+\/index\.ts$/.test(path))
			.flatMap(([index, source]) => {
				const folder = index.slice(0, index.lastIndexOf('/'));
				const kind = folder.slice(folder.lastIndexOf('/') + 1);
				const from = `'[^']*ui/${kind}(?:/index\\.(?:ts|js))?'`;
				const used = new Set<string>();
				for (const [path, text] of Object.entries(product)) {
					if (path === index) continue;
					const spaces = [...text.matchAll(new RegExp(`import \\* as (\\w+) from ${from}`, 'g'))];
					if (path.startsWith(`${folder}/`))
						spaces.push(...text.matchAll(/import \* as (\w+) from '\.\/index\.(?:ts|js)'/g));
					for (const [, space] of spaces)
						for (const [, name] of text.matchAll(new RegExp(`\\b${space}\\.(\\w+)`, 'g')))
							used.add(name);
					for (const [, block] of text.matchAll(
						new RegExp(`import (?:type )?\\{([^}]*)\\} from ${from}`, 'g')
					))
						for (const part of block.split(','))
							used.add(part.replace('type ', '').split(' as ')[0].trim());
				}
				const parts = new Map<string, string[]>();
				for (const [, block] of source.matchAll(/export \{([^}]*)\}/g))
					for (const { part, name } of names(block))
						parts.set(part, [...(parts.get(part) ?? []), name]);
				return [...parts]
					.filter(([, known]) => !known.some((name) => used.has(name)))
					.map(([part]) => `${kind}: ${part}`);
			});
		expect(unused).toEqual([]);
	});

	it('draws no box by hand in a tab of the system page or of the values', () => {
		// "Cards": a figure with its word is `StatTile`, every other box a `Card`.
		const TABS = /\/components\/(?:system\/|\w+ValuesTab\.svelte$)/;
		const drawn = classRule(box);
		shows(
			drawn,
			[
				'flex flex-col gap-0.5 rounded-xl bg-surface px-3.5 py-3',
				'flex flex-col gap-1 border p-4 sm:rounded-xl'
			],
			['h-3 overflow-hidden rounded-full bg-muted', 'rounded-lg px-2']
		);
		expect(offenders((source, path) => (TABS.test(path) ? drawn(source, path) : null))).toEqual([]);
		// The tiles are cards: no `cardVariants` on a `div` there either.
		expect(
			offenders((source, path) => (TABS.test(path) ? line(source, /cardVariants\(/) : null))
		).toEqual([]);
	});

	it('draws no card by hand', () => {
		// "Cards": border and a card's radius on an element that is no control. What the section
		// names as no card stands here with its reason; this list may only shrink.
		const NO_CARD = new Set([
			'/src/lib/components/CodeBlock.svelte', // the block itself
			'/src/lib/components/IconPicker.svelte', // the frame of the chosen icon
			'/src/lib/components/SecretField.svelte', // a value to copy, like a field
			'/src/lib/components/TotpCard.svelte', // the frame of the QR code
			'/src/lib/components/document/CandidateList.svelte', // the chosen row
			'/src/lib/components/document/ProcessingGraph.svelte', // the panel of a step
			'/src/lib/components/document/ProcessingTimeline.svelte', // the panel of a step
			'/src/lib/components/templates/CodeEditor.svelte' // a field
		]);
		const PLAIN = 'div section article aside form figure ul ol li dl p span pre'.split(' ');
		const byHand = elementRule(
			PLAIN,
			(classes) =>
				sets(classes, 'border') &&
				sets(classes, /^rounded-(?:lg|xl|2xl)$/) &&
				!sets(classes, 'border-dashed')
		);
		shows(
			byHand,
			['flex rounded-xl border bg-card p-3', 'sm:rounded-lg sm:border'],
			['rounded-2xl border border-dashed', 'rounded-xl border-t']
		);
		expect(byHand(`<ul class={cn('rounded-lg', wide && 'border')}></ul>`, '')).not.toBeNull();
		expect(byHand('<button class="rounded-xl border"></button>', '')).toBeNull();
		expect(
			offenders(
				(source, path) => (path.includes('/components/ui/') ? null : byHand(source, path)),
				{ except: NO_CARD }
			)
		).toEqual([]);
	});

	it('draws the text of a machine with CodeBlock', () => {
		// "Code blocks": the text of a document alone fills a pane of its own.
		expect(
			offenders((source) => line(source, /<pre\b/), {
				except: [
					'/src/lib/components/CodeBlock.svelte',
					'/src/lib/components/document/DocumentText.svelte'
				]
			})
		).toEqual([]);
	});

	it('draws a lane with LaneBadge, never with a bare badge in its tone', () => {
		// "Badges": a lane is its icon and its word; `LaneBadge` alone hands a lane to `Badge`.
		const bare = /<Badge\b[^>]*\bvariant=\{[^}]*\blane\b[^}]*\}/i;
		expect(
			offenders((source) => bare.exec(source)?.[0] ?? null, {
				except: ['/src/lib/components/LaneBadge.svelte']
			})
		).toEqual([]);
		expect(bare.test('<Badge variant={flow.lane} size="md">')).toBe(true);
		expect(bare.test('<LaneBadge lane={flow.lane} size="md" />')).toBe(false);
	});

	it('marks a target as small only where DESIGN.md names the exception', () => {
		// "Touch targets": the layout spec skips what carries the mark. This list may only shrink.
		const SMALL = new Set([
			'/src/lib/components/document/ProcessingBand.svelte',
			'/src/lib/components/PeriodFacet.svelte'
		]);
		expect(offenders((source) => line(source, /data-small-target/), { except: SMALL })).toEqual([]);
		for (const path of SMALL) expect(components[path]).toContain('data-small-target');
	});

	it('reckons the hit area of a small control on a phone, never counts it by hand', () => {
		// `max-sm:hit-area` ("Touch targets"): an inset counted from the size drawn forgets the
		// border, inside which it starts. The layout spec measures what comes of it.
		const counted = classRule(
			({ core, variants }) =>
				/^-inset-/.test(core) && ['max-sm', 'after'].every((variant) => variants.includes(variant))
		);
		shows(
			counted,
			['relative h-8 max-sm:after:-inset-y-1.5', 'after:max-sm:-inset-1'],
			['max-sm:hit-area', 'after:-inset-x-3']
		);
		expect(offenders(counted)).toEqual([]);
	});

	it('takes the address of a page from the one module of addresses', () => {
		// What a page writes into a link another reads: both stand in `lib/addresses.ts`.
		const written =
			/BASE\}\/(?:inbox|documents|rules|webhooks|system|settings|admin)\b|['"]\?tab=|`\?tab=\$\{/;
		expect(
			offenders((source) => line(source, written), { except: ['/src/lib/addresses.ts'] })
		).toEqual([]);
	});

	it('sets an inline style only where DESIGN.md names the file', () => {
		// Classes carry the look; a style of its own is for a size or a place that comes from
		// data (DESIGN.md, "Exceptions").
		expect(
			offenders(
				(source, path) => (path.includes('/components/ui/') ? null : line(source, INLINE_STYLE)),
				{ except: EXCEPTIONS.inlineStyle }
			)
		).toEqual([]);
	});

	it('writes a colour as a value only where DESIGN.md names the file', () => {
		expect(
			offenders((source) => line(source, COLOUR_VALUE), { except: EXCEPTIONS.colourValue })
		).toEqual([]);
	});

	it('notices an inline style and a colour as a value', () => {
		expect(INLINE_STYLE.test('<div style="width: 3px">')).toBe(true);
		expect(INLINE_STYLE.test('<div style={crop}>')).toBe(true);
		expect(INLINE_STYLE.test('<div class="bar" style:width="{share}%">')).toBe(true);
		expect(INLINE_STYLE.test("formatNumber(value, { style: 'percent' })")).toBe(false);
		expect(INLINE_STYLE.test('const style = shown ? a : b;')).toBe(false);
		expect(COLOUR_VALUE.test('class="bg-[#b45309]"')).toBe(true);
		expect(COLOUR_VALUE.test("const ground = '#fff';")).toBe(true);
		expect(COLOUR_VALUE.test('fill="hsl({hue} 55% 42%)"')).toBe(true);
		expect(COLOUR_VALUE.test('// The facts the documents have (#145)')).toBe(false);
		expect(
			COLOUR_VALUE.test('hover:bg-[color-mix(in_oklch,var(--secondary),var(--foreground)_5%)]')
		).toBe(false);
	});

	it('says that nothing is there only with EmptyNote', () => {
		// A dashed box of muted words (DESIGN.md, "States"); `size="sm"` inside a dialog.
		const empty = classRule(
			({ core }, beside) =>
				core === 'border-dashed' &&
				sets(beside, /^rounded-(?:xl|2xl)$/) &&
				sets(beside, 'text-muted-foreground')
		);
		shows(
			empty,
			['rounded-xl border border-dashed p-4 text-muted-foreground'],
			['rounded-full border border-dashed text-muted-foreground', 'rounded-xl border border-dashed']
		);
		expect(offenders(empty, { except: ['/src/lib/components/EmptyNote.svelte'] })).toEqual([]);
	});

	it('says that a card or list holds nothing only with EmptyNote', () => {
		// A paragraph of muted words with its own measure and grade at every place (DESIGN.md,
		// "States"): in a dense card it is `EmptyNote size="line"`. What stands here is no empty
		// card: a search inside a picker that found nothing, and a value that reads "none". This
		// list may only shrink.
		const OTHER: ReadonlySet<string> = new Set([
			'assignment_none_found',
			'icon_search_none',
			'lens_filter_none',
			'signal_none',
			'summary_neighbours_none'
		]);
		const nothing = /^\s*\{m\.((?:\w+_)?(?:none|empty|nothing)(?:_\w+)?)\([^<]*\)\}\s*<\/p>$/;
		const said = (source: string) =>
			elementsOf(source, 'p')
				.filter((node) => sets(classesOf(node, source), 'text-muted-foreground'))
				.map((node) => {
					const { start, end } = node as { start?: number; end?: number };
					return source.slice(start, end).slice(tagOf(node, source).length);
				})
				.flatMap((text) => nothing.exec(text)?.[1] ?? []);
		expect(said('<p class={cn("text-muted-foreground")}>{m.signal_none()}</p>')).toEqual([
			'signal_none'
		]);
		const all = new Set(Object.values(components).flatMap(said));
		expect([...all].sort()).toEqual([...OTHER].sort());
	});

	it('draws a card of a choice only as ChoiceCard', () => {
		// A radio alone is the start of a card (DESIGN.md, "Checkboxes, radios, switches"): one
		// look for chosen, a border and the panel, no ring.
		expect(
			offenders(
				(source, path) =>
					path.includes('/components/ui/')
						? null
						: (tags(source, 'ChoiceBox').find((tag) => /\stype="radio"/.test(tag)) ?? null),
				{ except: ['/src/lib/components/ChoiceCard.svelte'] }
			)
		).toEqual([]);
	});

	it('draws a chip only as Chip or TagChip', () => {
		// A pill of 24 or 32 pixels as a link or a label (DESIGN.md, "Chips").
		const pill = elementRule(['a', 'span'], (classes) =>
			['rounded-full', /^h-(?:6|8)$/, /^px-(?:2|3)(?:\.5)?$/].every((core) => sets(classes, core))
		);
		expect(pill('<a class="flex h-8 rounded-full border px-3">x</a>', '')).not.toBeNull();
		expect(pill('<span class="h-5 rounded-full px-2">x</span>', '')).toBeNull();
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/') || /\/(?:Tag)?Chip\.svelte$/.test(path)
					? null
					: pill(source, path)
			)
		).toEqual([]);
	});

	it('greys what is disabled at one strength, half', () => {
		// DESIGN.md, "Components": `disabled:`, `data-disabled:`, `has-disabled:` and the like
		// dim to `opacity-50` only, in the primitives as in the app's components; `opacity-100`
		// takes a box's own greying back where its frame greys it whole (`Choice`, `ChoiceCard`).
		const greyed = classRule(
			({ core, variants }) =>
				variants.some((variant) => variant.includes('disabled')) &&
				/^opacity-(?!(?:50|100)$)/.test(core)
		);
		shows(
			greyed,
			['disabled:opacity-60', 'sm:group-has-disabled/row:opacity-[0.4]'],
			['disabled:opacity-50', 'has-disabled:opacity-100', 'opacity-70']
		);
		expect(offenders(greyed)).toEqual([]);
		// So does a class that a condition on being disabled adds, not only a variant:
		// `disabled && '… opacity-50'`, `isDisabled ? '… opacity-50' : …`,
		// `class:opacity-50={disabled}`. Not `!disabled`, nor a condition by another name, of
		// which no pattern can tell whether it means disabled.
		const condition = /(?<![!\w.$])[\w.$]*disabled\w*\s*(?:&&|\?)\s*(['"`])((?:(?!\1).)*)\1/gis;
		const directive = /class:([^\s=]+)=\{\s*[\w.$]*disabled\w*\s*\}/gi;
		const added = (source: string) =>
			[
				...[...source.matchAll(condition)].map(([found, , classes]) => ({ found, classes })),
				...[...source.matchAll(directive)].map(([found, classes]) => ({ found, classes }))
			].find(({ classes }) =>
				classes
					.split(/\s+/)
					.map(utility)
					.some(({ core }) => /^opacity-(?!50$)/.test(core))
			)?.found ?? null;
		for (const own of ["{disabled && 'sm:opacity-60'}", 'class:opacity-40={isDisabled}']) {
			expect(added(own), own).not.toBeNull();
		}
		expect(added("{disabled ? 'opacity-50' : 'opacity-60'}")).toBeNull();
		expect(offenders(added)).toEqual([]);
	});

	it('places the focus once an entry is deleted', () => {
		// "Destructive actions": `without` (`lib/entries.ts`) takes the deleted row out, and the
		// focus goes with it. Where the button of a new entry stands elsewhere, that place does it.
		const MASTER_DATA = '/src/routes/(app)/admin/master-data/+page.svelte';
		const PLACED_IN: Record<string, string> = {
			'/src/lib/tokens.svelte.ts': '/src/lib/components/TokensCard.svelte',
			'/src/lib/switch-list.svelte.ts': '/src/lib/components/system/IntakeTab.svelte',
			'/src/lib/components/MasterDataList.svelte': MASTER_DATA,
			'/src/lib/components/FieldsPanel.svelte': MASTER_DATA,
			'/src/lib/components/TagsPanel.svelte': MASTER_DATA
		};
		const takers = Object.entries(product).filter(([, source]) =>
			/import \{[^}]*\bwithout\b[^}]*\} from '#lib\/entries\.ts'/.test(source)
		);
		expect(takers.length).toBeGreaterThanOrEqual(10);
		const taking = new Set(takers.map(([path]) => path));
		expect(Object.keys(PLACED_IN).filter((path) => !taking.has(path))).toEqual([]);
		for (const [path] of takers) {
			expect(components[PLACED_IN[path] ?? path], path).toMatch(/\bfocusAfterDelete\(/);
		}
		// So does a component that asks before it deletes something, also where the API answers what
		// is left; but for these.
		const ELSEWHERE = [
			// The page goes with its entry.
			'/src/routes/(app)/rules/[id]/+page.svelte',
			'/src/routes/(app)/system/folders/[id]/+page.svelte',
			'/src/routes/(app)/system/mailboxes/[id]/+page.svelte',
			'/src/routes/(app)/webhooks/[id]/+page.svelte',
			// The list the field stands in places it (above).
			'/src/lib/components/FieldDialog.svelte',
			// No row goes: a user's second factor and linked account, the caller's own, the mark
			// that a document was seen.
			'/src/lib/components/UserManage.svelte',
			'/src/routes/(app)/settings/+page.svelte',
			'/src/routes/(app)/inbox/+page.svelte'
		];
		expect(
			Object.entries(components)
				.filter(([, source]) => /<ConfirmDialog\b/.test(source) && /\bapi\.DELETE\(/.test(source))
				.filter(([, source]) => !/\bfocusAfterDelete\(/.test(source))
				.map(([path]) => path)
				.sort()
		).toEqual(ELSEWHERE.sort());
	});

	it('names the action of a dialog short enough for the bar of a phone', () => {
		// "Phone editor bar": a longer label of the desktop has its short verb
		// (`shortSubmitLabel`); it would take the title's room.
		const LONGEST = 15;
		const frames = [
			'FormDialog',
			'EditorShell',
			'PasswordDialog',
			'CodeDialog',
			'MasterDataDialog'
		];
		const long = offenders((source) => {
			for (const tag of frames.flatMap((frame) => tags(source, frame))) {
				const said = /\bshortSubmitLabel=\{([\s\S]*?)\}\s*(?:\w[\w:-]*|\/?>|\{)/.exec(tag);
				const label = said ?? /\bsubmitLabel=\{([\s\S]*?)\}\s*(?:\w[\w:-]*|\/?>|\{)/.exec(tag);
				for (const [, key] of (label?.[1] ?? '').matchAll(/\bm\.(\w+)\(/g)) {
					const texts = [de, en].map((messages) => (messages as Record<string, string>)[key]);
					if (texts.some((text) => text.length > LONGEST)) return `${key} (${texts.join(', ')})`;
				}
			}
			return null;
		});
		expect(long).toEqual([]);
	});

	it('draws the bar of an editor on a phone once', () => {
		// "Abbrechen", the title, the submit (DESIGN.md, "Dialogs, sheets, editors").
		expect(
			offenders(classRule(/^grid-cols-\[1fr_auto_1fr\]$/), {
				except: ['/src/lib/components/PhoneEditorBar.svelte']
			})
		).toEqual([]);
	});

	it('draws a chip of a tag and an eyebrow only through their components', () => {
		// "Chips": a tag, topic or group is a `TagChip`, which alone reads `chipLook()` (a search
		// marks its letters in the name through the chip's `name`); "Typography": the small label
		// in capitals above a group is an `Eyebrow`.
		expect(
			offenders((source) => line(source, /\bchipLook\(/), {
				except: ['/src/lib/components/TagChip.svelte']
			})
		).toEqual([]);
		const eyebrow = classRule(
			({ core }, beside) => core === 'uppercase' && sets(beside, /^tracking-wide/)
		);
		shows(
			eyebrow,
			['text-xs tracking-wide uppercase', 'uppercase sm:tracking-wide', 'tracking-wider uppercase'],
			['uppercase', 'font-semibold tracking-wide']
		);
		expect(offenders(eyebrow, { except: ['/src/lib/components/page/Eyebrow.svelte'] })).toEqual([]);
	});

	it('keeps the colours of the tags to the tags', () => {
		// A tag's colour says which tag it is (DESIGN.md, "Chips"): only `chipLook()` and the colour
		// picker name them, and the tile of a field's data type, one fixed colour per data type; a
		// mark of another kind is a `Badge`.
		expect(
			offenders((source) => line(source, /\(--tag-/), {
				except: [
					'/src/lib/colors.ts',
					'/src/lib/components/ColorPicker.svelte',
					'/src/lib/field-type-look.ts'
				]
			})
		).toEqual([]);
	});

	it('sizes buttons by their size, never by a height of their own', () => {
		// `Button` takes a finger's 44 pixels on a phone by itself (DESIGN.md, "Buttons", "Touch
		// targets"); `min-h-*` is no height of its own.
		const own = elementRule(['Button', 'IconButton'], (classes) =>
			sets(classes, /^(?:h|size)-[\d[(]/)
		);
		for (const height of ['h-9', 'lg:h-12', 'data-[state=open]:size-8', 'h-[30px]']) {
			expect(own(`<Button class="${height}">x</Button>`, ''), height).not.toBeNull();
		}
		expect(own('<Button class="h-auto min-h-11 w-9">x</Button>', '')).toBeNull();
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : own(source, path)), {
				except: ['/src/lib/components/IconButton.svelte']
			})
		).toEqual([]);
	});

	it('keeps the reach of an inline button, and keeps it out of running text', () => {
		// DESIGN.md, "Buttons": `inline` carries its 24 px, and 44 px on a phone, itself; a page
		// neither takes it back (`min-h-0`, `min-w-0`, `sm:min-h-0`, `h-*`, `size-*`, also through
		// a class constant) nor sets it by hand (`min-h-11`). A word in running text (`p`) is a
		// `text` button.
		const inline = (tree: unknown, source: string) =>
			nodesOf(
				tree,
				(node) =>
					node.type === 'Component' &&
					node.name === 'Button' &&
					/\ssize="inline"/.test(tagOf(node, source))
			);
		const wrong = (source: string): string | null => {
			const handled = inline(treeOf(source).fragment, source).filter((node) =>
				sets(classesOf(node, source), /^(?:min-h|min-w|h|size)-(?!auto$)/)
			);
			const inText = elementsOf(source, 'p').flatMap((node) => inline(node.fragment, source));
			const found = [...handled, ...inText][0];
			return found ? tagOf(found, source) : null;
		};
		for (const sample of [
			'<Button size="inline" class="sm:min-h-0 text-meta">b</Button>',
			'<script>const INLINE = \'min-h-11\';</script><Button size="inline" class={cn(INLINE)}>b</Button>',
			'<p>a <Button size="inline">b</Button></p>'
		]) {
			expect(wrong(sample), sample).not.toBeNull();
		}
		for (const sample of [
			'<Button size="inline" class="block h-auto p-0">b</Button>',
			'<p>a</p><div><Button size="inline">b</Button></div>',
			'<Button size="text" class="min-h-0">b</Button>'
		]) {
			expect(wrong(sample), sample).toBeNull();
		}
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : wrong(source)), {
				files: components
			})
		).toEqual([]);
	});

	it('shows only the icon of an sm button on a phone through its size, never by hand', () => {
		// DESIGN.md, "Buttons": an `sm` button whose word is for a screen reader on a phone
		// (`max-sm:sr-only`) is `sm-phone-icon`, which makes it 44 px wide there; an `sm` button
		// with that word, or narrowed by its own class (`max-sm:w-11`, `max-sm:px-0`, also through a
		// class constant), is refused.
		const onPhone = (node: Node, source: string, core: RegExp) =>
			sets(
				classesOf(node, source).filter(({ variants }) => variants.includes('max-sm')),
				core
			);
		const byHand = (source: string): string | null => {
			const found = elementsOf(source, 'Button').find(
				(node) =>
					/\ssize="sm"/.test(tagOf(node, source)) &&
					(onPhone(node, source, /^(?:w-11|px-0)$/) ||
						nodesOf(node.fragment, ({ attributes }) => Array.isArray(attributes)).some((inside) =>
							onPhone(inside, source, /^sr-only$/)
						))
			);
			return found ? tagOf(found, source) : null;
		};
		for (const sample of [
			'<Button size="sm" class="max-sm:w-11!">b</Button>',
			'<Button size="sm"><Plus /><span class="max-sm:sr-only">b</span></Button>'
		]) {
			expect(byHand(sample), sample).not.toBeNull();
		}
		expect(byHand('<Button size="sm" class="px-0"><b class="sr-only">b</b></Button>')).toBeNull();
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : byHand(source)), {
				files: components
			})
		).toEqual([]);
	});

	it('shows every size of a button in the style guide and has a caller for it', () => {
		// DESIGN.md, "Living style guide": each size of `Button` stands on `/dev/components` and is
		// used somewhere else; the sizes are read from `buttonVariants`.
		const guide = components['/src/routes/(app)/dev/components/+page.svelte'];
		const sizeOf = (tag: string) => /\ssize="([\w-]+)"/.exec(tag)?.[1];
		const shown = (name: string) => tags(guide, name).map(sizeOf);
		const others = Object.entries(components).filter(
			([path]) =>
				path !== '/src/routes/(app)/dev/components/+page.svelte' &&
				!path.startsWith('/src/lib/components/ui/button/')
		);
		// A caller names the size on a `Button`, or computes it there and holds its name as a literal.
		const computed = (tag: string) => /\ssize=\{|\s\{size\}/.test(tag);
		const used = (size: string) =>
			others.some(([path, source]) => {
				if (size === 'icon' || size === 'icon-sm')
					return path.endsWith('/components/IconButton.svelte');
				const buttons = tags(source, 'Button');
				if (size === 'default') return buttons.some((tag) => !sizeOf(tag) && !computed(tag));
				return (
					buttons.some((tag) => sizeOf(tag) === size) ||
					(buttons.some(computed) && (source.includes(`'${size}'`) || source.includes(`"${size}"`)))
				);
			});
		const sizes = Object.keys(buttonVariants.variants.size);
		expect(sizes).toContain('stack');
		const unshown = sizes.filter((size) => {
			if (size === 'default') return !shown('Button').includes(undefined);
			if (size === 'icon') return !shown('IconButton').includes(undefined);
			if (size === 'icon-sm') return !shown('IconButton').includes('sm');
			return !shown('Button').includes(size);
		});
		expect(unshown).toEqual([]);
		expect(sizes.filter((size) => !used(size))).toEqual([]);
	});

	it('tells a date typed in part, or a period it cannot read, from none', () => {
		// "Fields": the value is empty then; saved, it would take away what is stored. Who shows
		// such a field hears of it (`onunreadable`), or sends nothing without a date.
		const NEEDS_A_DATE = [
			'/src/lib/components/document/KeepingCard.svelte',
			'/src/lib/components/document/ReceiptEdit.svelte',
			'/src/lib/components/document/ResubmitDialog.svelte',
			'/src/lib/components/system/MailboxDialog.svelte',
			// The filters: a condition that is not complete does not apply.
			'/src/lib/components/FilterConditions.svelte'
		];
		const FIELDS = [
			'DateInput',
			'PeriodInput',
			'FieldValueInput',
			'ValueInput',
			'ConditionRow',
			'ActionRow'
		];
		expect(
			offenders(
				(source, path) =>
					path.startsWith('/src/routes/(app)/dev/')
						? null
						: (elementsOf(source, ...FIELDS)
								.filter((node) => !carries(node, 'onunreadable'))
								.map((node) => `<${node.name}> without onunreadable`)[0] ?? null),
				{ files: components, except: NEEDS_A_DATE }
			)
		).toEqual([]);
	});

	it('names every table, for the region it is while it scrolls sideways', () => {
		// "Tables": a table wider than its room scrolls in a region the keyboard reaches, which
		// needs a name (`label` of `Table.Root`).
		expect(
			offenders(
				(source) =>
					elementsOf(source, 'Table.Root').some((node) => !carries(node, 'label'))
						? '<Table.Root> without a label'
						: null,
				{ files: components }
			)
		).toEqual([]);
	});

	it('names its error at every field it marks as invalid', () => {
		// "Fields": the error below a field is tied to it with `aria-describedby` (`describedby`
		// at `DateInput` and `PeriodInput`). Not yet where the error stands at a row of a rule or is
		// the form's own. This list may only shrink.
		const NOT_YET = new Set([
			'/src/lib/components/SpaceDialog.svelte',
			'/src/lib/components/WebhookForm.svelte',
			'/src/lib/components/rules/ActionRow.svelte',
			'/src/lib/components/rules/ConditionRow.svelte',
			'/src/lib/components/rules/MailRuleForm.svelte',
			'/src/lib/components/rules/MailValueInput.svelte',
			'/src/lib/components/rules/ValueInput.svelte',
			'/src/lib/components/templates/TemplateEditor.svelte',
			'/src/lib/components/templates/TemplateInput.svelte'
		]);
		const FIELDS = [
			'Input',
			'Select',
			'SearchSelect',
			'DateInput',
			'PeriodInput',
			'CodeEditor',
			'input',
			'select',
			'textarea',
			'button'
		];
		const has = (node: Node, name: string) => carries(node, name) || carries(node, `aria-${name}`);
		const untied = (source: string) =>
			elementsOf(source, ...FIELDS)
				.filter((node) => has(node, 'invalid') && !has(node, 'describedby'))
				.map((node) => `<${node.name}> without its error`)[0] ?? null;
		expect(untied('<Input id="a" aria-invalid={error ? true : undefined} />')).not.toBeNull();
		expect(untied('<DateInput {invalid} />')).not.toBeNull();
		expect(untied('<DateInput invalid={!!error} describedby={errorId} />')).toBeNull();
		expect(untied('<DateInput {invalid} {describedby} />')).toBeNull();
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : untied(source)), {
				files: components,
				except: NOT_YET
			})
		).toEqual([]);
	});

	it('scrolls a row sideways with its fade only through lib/sideways.ts', () => {
		// "Tabs and switches": measured, marked and faded in one place, not once per component.
		const faded = classRule(/^(?:\[mask-image:|mask-)/);
		shows(faded, ['sm:[mask-image:linear-gradient(red,blue)]', 'mask-r-from-80%'], ['mask']);
		const marked = /data-more-(?:start|end)=/;
		expect(
			offenders((source, path) => faded(source, path) ?? line(source, marked), {
				except: ['/src/lib/sideways.ts']
			})
		).toEqual([]);
	});

	it('keeps the marks of a tone in the one map, with the one width of a dot', () => {
		// "Colour roles", lane tones: `tones.ts` alone knows mark, dot and stripe. A file that
		// says how a step looks (`step-look.ts`) names icon and word, no class of a lane.
		const steps = '/src/lib/step-look.ts';
		expect(classRule(/^[a-z-]+-lane-/)(modules[steps], steps)).toBeNull();
		// A dot's ground with its edge is `TONE_DOT`, never written out again.
		const dot = classRule(({ core }, beside) => {
			const tone = /^border-(lane-\w+|note)-foreground$/.exec(core)?.[1];
			return tone !== undefined && sets(beside, 'border-dot') && sets(beside, `bg-${tone}`);
		});
		shows(
			dot,
			['bg-lane-yellow border-dot size-3 border-lane-yellow-foreground'],
			['border-dot border-dashed border-muted-foreground']
		);
		expect(offenders(dot, { except: ['/src/lib/tones.ts'] })).toEqual([]);
		// No border around a box in a free width: `border-dot` is the one beyond the scale. (A
		// line drawn with one side of a box, a rail or a legend's sample, is no such border.)
		const free = classRule(/^border-\[(?:length:)?[\d.]+(?:px|rem)\]$/);
		shows(
			free,
			['size-4 rounded-full border-[1.5px]', 'sm:border-[length:0.1rem]'],
			['w-0 border-l-[3px] border-dashed']
		);
		expect(offenders(free)).toEqual([]);
	});

	it('draws no action on the colour of a lane', () => {
		// "Lane colours mean state, nothing else" (DESIGN.md, "Principles"): what one presses
		// takes a variant of `Button`. A hover on a lane's ground is the mark of such an action.
		const action = classRule(
			({ core, variants }) =>
				/^bg-lane-/.test(core) && variants.some((variant) => /(?:^|-)hover(?:\/|$)/.test(variant))
		);
		shows(
			action,
			['bg-lane-yellow ring-1 hover:bg-lane-yellow/70', 'group-hover/row:bg-lane-red'],
			['bg-lane-yellow text-lane-yellow-foreground hover:underline']
		);
		expect(offenders(action)).toEqual([]);
	});

	it('gives an alert with a tone no second icon', () => {
		// DESIGN.md, "Alerts": the variant brings its icon.
		const second = (source: string): string | null => {
			const icons = new Set(
				[...source.matchAll(/import (\w+) from '@lucide\/svelte\/icons\//g)].map(([, name]) => name)
			);
			for (const alert of elementsOf(source, 'Alert.Root')) {
				if (!attributesOf(alert).some(({ name }) => name === 'variant')) continue;
				const icon = (alert.fragment as { nodes: Node[] }).nodes.find(({ name }) =>
					icons.has(name ?? '')
				);
				if (icon) return `<${icon.name} />`;
			}
			return null;
		};
		expect(offenders(second, { files: components })).toEqual([]);
		const alert = (attributes: string) =>
			`<script>import Info from '@lucide/svelte/icons/info';</script>` +
			`<Alert.Root${attributes}><Info /><Alert.Title>x</Alert.Title></Alert.Root>`;
		expect(second(alert(' variant="note"'))).toBe('<Info />');
		// A plain one brings none.
		expect(second(alert(''))).toBeNull();
	});

	it('keeps the buttons in an alert in their variant, never in its tone', () => {
		// DESIGN.md, "Alerts": a button in an alert is a Button of its variants.
		const tinted = (source: string): string | null => {
			const found = elementsOf(source, 'Alert.Root')
				.flatMap(({ fragment }) =>
					nodesOf(fragment, ({ name }) => name === 'Button' || name === 'IconButton')
				)
				.find((node) =>
					sets(
						classesOf(node, source),
						/^(?:bg|text|border)-(?:note|lane|primary|destructive|caution|warning)(?!\w)/
					)
				);
			return found ? tagOf(found, source) : null;
		};
		const alert = (classes: string) =>
			`<Alert.Root variant="note"><Button class="${classes}">b</Button></Alert.Root>`;
		expect(tinted(alert('mt-2 sm:hover:bg-lane-yellow/40'))).not.toBeNull();
		expect(tinted(alert('mt-2 bg-card text-meta'))).toBeNull();
		expect(offenders(tinted, { files: components })).toEqual([]);
	});

	it('takes dates and times through DateInput, never a field in the language of the browser', () => {
		// The stand-in of `DateInput` in the component tests (`lib/testing`) is no view.
		expect(
			offenders((source, path) =>
				path.startsWith('/src/lib/testing/')
					? null
					: line(source, /\btype=[^\n]*?["'](?:date|datetime-local|time|month|week)["']/)
			)
		).toEqual([]);
	});

	it('puts "Abbrechen" before the primary action, never after it', () => {
		// A footer reads "Abbrechen" (ghost), then the primary action (no variant): a primary
		// button directly followed by a ghost one turns the order round.
		expect(
			offenders((source) => {
				let from = 0;
				let previous: { tag: string; end: number } | null = null;
				for (const tag of tags(source, 'Button')) {
					const start = source.indexOf(tag, from);
					from = start + tag.length;
					if (
						previous &&
						/^\s*$/.test(source.slice(previous.end, start)) &&
						!/\bvariant=/.test(previous.tag) &&
						/\bvariant="ghost"/.test(tag)
					)
						return previous.tag.split('\n')[0];
					const close = /<\/Button\s*>/g;
					close.lastIndex = from;
					const closed = close.exec(source);
					previous = closed ? { tag, end: closed.index + closed[0].length } : null;
				}
				return null;
			})
		).toEqual([]);
	});

	it('marks "Abbrechen" of a page form, a link, as what drops the changes', () => {
		// "Saving and leaving": the guard asks at every other link. A click that says so itself
		// (`onclick`) says it too where the link opens in another tab.
		const says = (node: Node) =>
			nodesOf(
				node.fragment,
				({ type, property }) => type === 'MemberExpression' && (property as Node).name === 'cancel'
			).length > 0;
		const unmarked = (source: string) =>
			elementsOf(source, 'Button', 'a')
				.filter((node) => carries(node, 'href') && says(node))
				.filter((node) => !carries(node, 'data-discards') || carries(node, 'onclick'))
				.map(() => 'a link "Abbrechen" without data-discards, or with onclick')[0] ?? null;
		expect(unmarked('<Button {href} onclick={leave}>{m.cancel()}</Button>')).not.toBeNull();
		expect(unmarked('<Button {href} variant="ghost">{m.cancel()}</Button>')).not.toBeNull();
		expect(unmarked('<Button {href} data-discards>{m.cancel()}</Button>')).toBeNull();
		expect(offenders(unmarked, { files: components })).toEqual([]);
	});

	it("shows a run's progress only in the selection bar of a run on many", () => {
		expect(
			offenders(
				(source, path) => (path.includes('/components/ui/') ? null : line(source, /<Progress\b/)),
				{ except: PROGRESS }
			)
		).toEqual([]);
	});

	it('chooses a contact or a document type by searching, never from a plain Select', () => {
		// One of many by searching (DESIGN.md, "Fields"): a select of contacts names them in its
		// label, its options or the variables that hold them.
		const many = /contact|lookup\.documentTypes\b|\btypes\.map\(/i;
		expect(
			offenders((source) => tags(source, 'Select').find((tag) => many.test(tag)) ?? null)
		).toEqual([]);
	});

	it('builds every rule, of documents and of mails, from one set of parts', () => {
		const own = (name: string) => `/src/lib/components/rules/${name}.svelte`;
		expect(
			offenders((source) => line(source, /m\.rule_mode_(?:all|any)\(/), {
				except: [own('ModeSelect')]
			})
		).toEqual([]);
		expect(
			offenders((source) => line(source, /<RowButtons\b/), {
				except: [own('RuleRow'), own('ConditionGroup')]
			})
		).toEqual([]);
		expect(
			offenders((source) => line(source, /m\.rule_group_(?:fold|unfold)\(/), {
				except: [own('DryRunGroup')]
			})
		).toEqual([]);
		// One tree of conditions: the group and its reading are built once, for every kind.
		expect(
			offenders((source) => line(source, /m\.rule_(?:negate|add_group)\(/), {
				except: [own('ConditionGroup')]
			})
		).toEqual([]);
		expect(
			offenders((source) => line(source, /m\.rule_group_(?:not_)?(?:all|any)\(/), {
				except: ['/src/lib/rules/tree.ts']
			})
		).toEqual([]);
		// One switch and one way to switch, for rules, mailboxes and webhooks (`lib/rules/switch.ts`).
		expect(
			offenders((source) => line(source, /m\.rule_switch_(?:on|off)\(/), {
				except: [own('RuleSwitch')]
			})
		).toEqual([]);
		const switched = /m\.(?:rule|mailbox|webhook)_switched_(?:on|off)\(/;
		expect(
			offenders((source) => line(source, switched), { except: ['/src/lib/rules/switch.ts'] })
		).toEqual([]);
		for (const form of ['RuleBuilder', 'MailRuleForm']) {
			expect(components[own(form)]).toMatch(/<ConditionGroup\b/);
		}
		for (const view of ['RuleView', 'ChannelRuleView']) {
			expect(components[own(view)]).toMatch(/<ConditionTree\b/);
		}
	});

	it('spaces every page by gap-6 on every width, the document page by gap-4', () => {
		const gaps = (classes: Utility[]) => classes.filter(({ core }) => /^gap(?:-y)?-/.test(core));
		const spaced = (source: string, wanted: string): string | null => {
			const frame = (treeOf(source).fragment.nodes as unknown as Node[])
				.filter(({ name }) => name === 'div')
				.map((node) => classesOf(node, source))
				.find((classes) => sets(classes, 'flex-col') && gaps(classes).length > 0);
			const other = gaps(frame ?? []).find(({ written }) => written !== wanted);
			return other ? `page frame ${other.written}` : null;
		};
		expect(spaced('<div class="flex flex-col gap-5"></div>', 'gap-6')).not.toBeNull();
		expect(spaced('<div class="flex flex-col gap-6 sm:gap-8"></div>', 'gap-6')).not.toBeNull();
		expect(spaced('<div class="flex flex-col gap-6"></div>', 'gap-6')).toBeNull();
		expect(
			offenders((source, path) => {
				if (!path.startsWith('/src/routes/(app)/') || !path.endsWith('/+page.svelte')) return null;
				const document = path === '/src/routes/(app)/documents/[id]/+page.svelte';
				return spaced(source, document ? 'gap-4' : 'gap-6');
			})
		).toEqual([]);
		expect(
			offenders(
				classRule(
					({ written }, beside) =>
						written === 'gap-4' && beside.some((other) => other.written === 'sm:gap-6')
				)
			)
		).toEqual([]);
	});

	it('formats in the language of the UI through lib/i18n.ts, never by a locale of its own', () => {
		// DESIGN.md, "Formats": dates, numbers and lists follow the UI language.
		const locale = /resolvedOptions\(\)\.timeZone|documentElement\.lang\b(?!\s*=)/;
		expect(offenders((source) => line(source, locale), { except: ['/src/lib/i18n.ts'] })).toEqual(
			[]
		);
		// A type of `Intl` formats nothing.
		const formats = (source: string, path: string): string | null =>
			nodesOf(
				treeOf(path.endsWith('.ts') ? asComponent(source) : source),
				({ type, name }) =>
					type === 'Identifier' && /^(?:Intl|toLocale\w*String)$/.test(name ?? ''),
				['TSQualifiedName']
			)[0]?.name ?? null;
		for (const own of [
			'now.toLocaleString()',
			'now?.toLocaleTimeString([], options)',
			"new Intl.DateTimeFormat('de').format(now)",
			'Intl.NumberFormat().format(3)',
			'(({ NumberFormat }) => NumberFormat().format(3))(Intl)'
		]) {
			expect(formats(`const text = ${own};`, 'own.ts'), own).not.toBeNull();
			expect(formats(`<p>{${own}}</p>`, 'Own.svelte'), own).not.toBeNull();
		}
		for (const other of [
			'let type: Intl.ListFormatType;',
			'// Intl.NumberFormat, toLocaleString()',
			'const lower = name.toLocaleLowerCase();'
		]) {
			expect(formats(other, 'other.ts'), other).toBeNull();
		}
		expect(
			offenders(formats, {
				except: [
					'/src/lib/i18n.ts',
					'/src/lib/dates.ts',
					// Sorts by the alphabet of the UI language (`listLocale`).
					'/src/lib/identifiers.ts',
					// Asks whether the browser knows the server's time zone.
					'/src/lib/server-day.svelte.ts'
				]
			})
		).toEqual([]);
	});

	it('takes today from the server’s day, never from the browser’s clock', () => {
		// "Resubmission and retention": due, expired, the first day a resubmission may take, a lens's
		// deadline and the periods that move with the day count today as the core does, in the time
		// zone of `TZ` (`lib/server-day.svelte.ts`), and go on with it at midnight; a day taken from a
		// time by its first ten characters (`isoDayUtc`) is the one in `lib/dates.ts`.
		const own =
			/\bnew Date\(\)|\bisoDay(?:Local|Utc|In)\(\s*Date\.now\(\)|\.toISOString\(\)\.slice\(0,\s*10\)/;
		expect(own.test('const today = isoDayLocal(new Date());')).toBe(true);
		expect(own.test('const today = new Date();')).toBe(true);
		expect(own.test('const today = new Date().toISOString().slice(0, 10);')).toBe(true);
		expect(own.test('const today = new Date(Date.now()).toISOString().slice(0, 10);')).toBe(true);
		expect(own.test('const today = serverDay.today();')).toBe(false);
		expect(
			offenders((source) => line(source, own), {
				except: ['/src/lib/dates.ts', '/src/lib/server-day.svelte.ts', ...EXCEPTIONS.browserClock]
			})
		).toEqual([]);
		// Where a resubmission or a retention date is shown or chosen, no clock of the browser.
		const states =
			/\/(?:resubmission\.ts|DocumentStateMarks\.svelte|KeepingCard\.svelte|RuleReviews\.svelte|ResubmitDialog\.svelte)$/;
		const named = Object.entries(product).filter(([path]) => states.test(path));
		expect(named).toHaveLength(5);
		expect(
			named
				.filter(([, source]) => /new Date\(\)|isoDayLocal\(|getDate\(\)/.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('asks before a destructive action in a dialog of size md', () => {
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/')
					? null
					: (tags(source, 'AlertDialog.Content').find((tag) => !/\ssize="md"/.test(tag)) ?? null)
			)
		).toEqual([]);
	});

	it('lists the appearances once', () => {
		const named = /m\.theme_(?:light|dark|system)\b/;
		expect(offenders((source) => line(source, named), { except: ['/src/lib/theme.ts'] })).toEqual(
			[]
		);
	});

	it('draws a dot of alert only as AlertDot, with its words', () => {
		// 8 px and round: the unread dot (`bg-primary`) is another, and so is the state of the search
		// index, a dot with a halo.
		const dot = classRule(
			({ core }, beside) =>
				core === 'size-2' && sets(beside, 'rounded-full') && !sets(beside, 'bg-primary')
		);
		shows(
			dot,
			['rounded-full bg-destructive size-2', 'inline-block sm:size-2 rounded-full'],
			['size-2 rounded-full bg-primary', 'size-2.5 rounded-full']
		);
		expect(
			offenders(dot, {
				except: [
					'/src/lib/components/AlertDot.svelte',
					'/src/lib/components/system/SearchTab.svelte'
				]
			})
		).toEqual([]);
	});

	it("gives the date picker's arrows and days and the rows of choice lists a finger's size", () => {
		const picker = components['/src/lib/components/DateInput.svelte'];
		expect(picker).toMatch(/<DatePicker\.Day\b[^>]*\bmax-sm:size-11\b/);
		// The arrows are drawn by the field itself, inside the library's part.
		for (const part of ['PrevButton', 'NextButton']) {
			const [, inside = ''] =
				new RegExp(`<DatePicker\\.${part}>([\\s\\S]*?)</DatePicker\\.${part}>`).exec(picker) ?? [];
			expect(inside).toMatch(/<button\b[^>]*\bmax-sm:size-11\b/);
		}
		for (const list of ['MultiPicker', 'FilterValues'])
			expect(components[`/src/lib/components/${list}.svelte`]).toMatch(
				// 44 px, or the 48 px of a row in a sheet from the bottom.
				/<(?:label|button)\b[^>]*\bmax-sm:min-h-1[12]\b/
			);
	});

	it('gives a section title its help through SectionTitle tip', () => {
		expect(
			offenders((source) => /<\/SectionTitle>\s*<InfoTip\b/.exec(source)?.[0] ?? null)
		).toEqual([]);
	});

	it('links inside DESIGN.md only to headings it has', () => {
		const anchors = new Set([...design.matchAll(/^#{2,4} (.+)$/gm)].map((match) => slug(match[1])));
		const links = [...design.matchAll(/\]\(#([^)]+)\)/g)].map((match) => match[1]);
		expect(links.filter((link) => !anchors.has(link))).toEqual([]);
	});

	it('pads a card by its size, never a flush card by hand', () => {
		// DESIGN.md, "Spacing and layout": `Card` sizes only; `flush` is for a card whose rows pad.
		const flush = /^<Card(?:\.Root)?\b[\s\S]*\ssize="flush"|cardVariants\(\{\s*size:\s*'flush'/;
		const padded = (source: string): string | null => {
			const found = elementsOf(source).find(
				(node) => flush.test(tagOf(node, source)) && sets(classesOf(node, source), /^p[xytrblse]?-/)
			);
			return found ? tagOf(found, source) : null;
		};
		for (const sample of [
			'<Card.Root size="flush" class="divide-y lg:px-4"><p>a</p></Card.Root>',
			'<Card as="ul" size="flush" class="p-[5px]"><li>a</li></Card>',
			"<div class={cn(cardVariants({ size: 'flush' }), 'flex', wide && 'pb-2')}></div>"
		]) {
			expect(padded(sample), sample).not.toBeNull();
		}
		for (const sample of [
			'<Card.Root size="flush" class="divide-y"><p class="p-4">a</p></Card.Root>',
			'<Card.Root size="sm" class="py-2">a</Card.Root>'
		]) {
			expect(padded(sample), sample).toBeNull();
		}
		expect(
			offenders((source, path) => (path.includes('/components/ui/') ? null : padded(source)), {
				files: components,
				except: EXCEPTIONS.flushPadding
			})
		).toEqual([]);
	});

	it('keeps the gap below the head of a card in Card.Header, once', () => {
		// DESIGN.md, "Cards": the head brings the gap to what follows it; the card, the head and what
		// follows add none.
		expect(components['/src/lib/components/ui/card/card-header.svelte']).toContain('not-last:mb-3');
		const own = /^-?(?:gap(?:-y)?|space-y|[mp][ytb])-/;
		const headed: string[] = [];
		expect(
			offenders((source, path) => {
				if (!path.endsWith('.svelte')) return null;
				for (const card of elementsOf(source, 'Card.Root')) {
					const parts = (card.fragment as { nodes: Node[] }).nodes.filter(({ name }) => name);
					const at = parts.findIndex(({ name }) => name === 'Card.Header');
					if (at < 0) continue;
					headed.push(path);
					const spaced = [card, parts[at]].find((node) => sets(classesOf(node, source), own));
					if (spaced) return tagOf(spaced, source);
					const next = parts[at + 1];
					if (next && sets(classesOf(next, source), /^-?[mp][yt]-/)) return tagOf(next, source);
				}
				return null;
			})
		).toEqual([]);
		// The style guide shows a card with head and content.
		expect(headed).toContain('/src/routes/(app)/dev/components/+page.svelte');
	});

	it('writes no link in `text-primary`: `brand` is the only link colour', () => {
		const wrong = elementRule(['a'], (classes) => sets(classes, /^text-primary(?![\w-])/));
		expect(offenders(wrong)).toEqual([]);
		for (const colour of ['text-primary', 'hover:text-primary', 'text-primary/80'])
			expect(
				wrong(`<a href="/" class="${colour} underline">A link</a>`, ''),
				colour
			).not.toBeNull();
		expect(
			wrong('<a href="/" class="bg-primary text-primary-foreground">A button</a>', '')
		).toBeNull();
	});

	it('underlines a link in a sentence, not only under the pointer', () => {
		// "Links": beside the text around it, a link is told by more than its colour.
		const told = ({ core, variants }: Utility) => core === 'underline' && variants.length === 0;
		const bare = (source: string) =>
			elementsOf(source, 'p')
				.flatMap(({ fragment }) => nodesOf(fragment, ({ name }) => name === 'a'))
				.some((link) => !classesOf(link, source).some(told))
				? '<a> in a <p>'
				: null;
		for (const sample of [
			'<p>Text <a href="/">here</a></p>',
			'<p>Text <a href="/" class="text-brand underline-offset-2 hover:underline">here</a></p>',
			'<p>Text <span><a href="/" class={textLink}>here</a></span></p>'
		]) {
			expect(bare(sample), sample).not.toBeNull();
		}
		for (const sample of [
			'<p>Text <a href="/" class="text-brand underline underline-offset-2">here</a></p>',
			'<p>Text <a href="/" class={cn(textLink, \'underline\')}>here</a></p>',
			'<a href="/" class="hover:underline">A link of its own</a>'
		]) {
			expect(bare(sample), sample).toBeNull();
		}
		expect(offenders(bare, { files: components })).toEqual([]);
	});

	it('says in a dialog itself that its text could not be copied', () => {
		// "Saving and leaving": `copyText` says so in a toast, over the dialog.
		const over = (source: string) =>
			/\bcopyText\b/.test(source) && elementsOf(source, 'Dialog.Content').length > 0
				? 'copyText'
				: null;
		expect(offenders(over, { files: components })).toEqual([]);
		const dialog = (call: string) => `<script>${call}</script><Dialog.Content>x</Dialog.Content>`;
		expect(over(dialog('copyText(body);'))).toBe('copyText');
		expect(over(dialog('writeClipboard(body);'))).toBeNull();
	});

	it('gives a date a column of its own: what it says stands below it, not beside it', () => {
		// "Forms": in a row the text about a date typed in part would take the field its width.
		const isDate = ({ type, name }: Node) => type === 'Component' && name === 'DateInput';
		const row = (source: string) => {
			const found = elementsOf(source).find((node) => {
				const classes = classesOf(node, source).map(({ written }) => written);
				if (!classes.includes('flex') || classes.includes('flex-col')) return false;
				return nodesOf(node.fragment, isDate, ['RegularElement', 'Component']).length > 0;
			});
			return found ? tagOf(found, source) : null;
		};
		expect(offenders(row, { files: components })).toEqual([]);
		const date = '{#if open}<DateInput label="Due" />{/if}';
		expect(row(`<div class="flex gap-1">${date}</div>`)).toBe('<div class="flex gap-1">');
		expect(
			row(`<div class="flex gap-1"><div class="flex flex-col">${date}</div></div>`)
		).toBeNull();
	});

	it('holds what a row runs by its own id, not one for all rows', () => {
		// "Lists": with one `busy` the answer to one row lets go of another that still waits.
		const shared = /\{busy === [\w.]+\.id\}/;
		expect(offenders((source) => line(source, shared), { files: components })).toEqual([]);
		expect('<Switch disabled={busy === hook.id} />').toMatch(shared);
		expect('<Button busy={busy.has(item.document.id)} />').not.toMatch(shared);
	});

	it('takes nobody away: after an `await`, a `goto` stands behind `still()`', () => {
		// "Saving and leaving": who went on while it waited stays where they are (`stillHere`), in
		// the app as before a page elsewhere (`location.assign`, `unsaved.pass`).
		const FUNCTIONS = ['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression'];
		const calls = (names: string[], { type, callee }: Node) =>
			type === 'CallExpression' && names.includes((callee as Node).name ?? '');
		const LEAVES = /^((window\.)?location\.(assign|replace)|unsaved\.pass)\(/;
		/** The calls that go elsewhere after waiting and do not ask, as `source` writes them. */
		const unasked = (source: string): string[] => {
			const written = ({ start, end }: Node) => source.slice(start as number, end as number);
			const goes = (node: Node) =>
				calls(['goto', 'gotoWithState'], node) ||
				(node.type === 'CallExpression' && LEAVES.test(written(node)));
			return nodesOf(treeOf(source), ({ type }) => FUNCTIONS.includes(type ?? '')).flatMap(
				({ body }) => {
					const starts = (pick: (node: Node) => boolean) =>
						nodesOf(body, pick, FUNCTIONS).map((node) => node.start as number);
					const waits = starts(
						({ type, argument }) => type === 'AwaitExpression' && !goes(argument as Node)
					);
					const asks = starts((node) => calls(['still'], node));
					return nodesOf(body, goes, FUNCTIONS)
						.filter(({ start }) => {
							const waited = waits.findLast((at) => at < (start as number));
							return (
								waited !== undefined && !asks.some((at) => at > waited && at < (start as number))
							);
						})
						.map(written);
				}
			);
		};
		for (const [sample, way] of [
			['async function remove() { await gone(); await goto(list); }', 'goto(list)'],
			['const go = async () => { if (still()) await gone(); void goto(list); };', 'goto(list)'],
			[
				'class Page { async remove() { try { await gone(); } finally { goto(list); } } }',
				'goto(list)'
			],
			['async function link() { await asked(); location.assign(at); }', 'location.assign(at)'],
			['async function link() { await asked(); unsaved.pass(go); }', 'unsaved.pass(go)']
		]) {
			expect(unasked(asComponent(sample)), sample).toEqual([way]);
		}
		for (const sample of [
			'async function remove() { await gone(); if (still()) await goto(list); }',
			'async function save() { await sent(); if (!still()) return; await goto(list); }',
			'async function open() { shut(); await goto(list); await tick(); }',
			'async function show() { if (open) { await goto(a); return; } await goto(b); }',
			'async function ask() { await question(() => goto(list)); }'
		]) {
			expect(unasked(asComponent(sample)), sample).toEqual([]);
		}
		const found = Object.entries(product)
			.filter(([, source]) => /\bgoto\w*\(|\blocation\.\w+\(|\bunsaved\.pass\(/.test(source))
			.flatMap(([path, source]) =>
				unasked(path.endsWith('.ts') ? asComponent(source) : source).map((way) => `${path}: ${way}`)
			);
		expect(found.toSorted()).toEqual([
			// Signed out.
			'/src/lib/components/AppShell.svelte: goto(loginHref(home()), { replace: true })',
			// `RuleForm` asks: it returns nothing once the person went on.
			'/src/lib/components/rules/ChannelRulePage.svelte: goto(savedRuleHref(saved.id, channel.kind))',
			// Asks whether the address still names what it looked up.
			'/src/routes/(app)/documents/[id]/+page.svelte: goto(whole, { replace: true, reset: false })',
			'/src/routes/(app)/rules/[id]/edit/+page.svelte: goto(savedRuleHref(saved.id))',
			'/src/routes/(app)/rules/new/+page.svelte: goto(savedRuleHref(rule.id))',
			// Signed in.
			'/src/routes/login/+page.svelte: goto(data.next, { replace: true })',
			'/src/routes/login/+page.svelte: window.location.replace(data.next)'
		]);
	});

	it('names a secret nobody saw: who has a `SecretDialog` asks whether one is still there', () => {
		// "Saving and leaving": it is shown once, and lost where the answer comes after one left.
		const silent = (source: string) =>
			tags(source, 'SecretDialog').length > 0 && !/\bstillHere\(/.test(source)
				? '<SecretDialog>'
				: null;
		expect(
			offenders(silent, { except: ['/src/routes/(app)/dev/components/+page.svelte'] })
		).toEqual([]);
		expect(silent('<SecretDialog secret={token} />')).toBe('<SecretDialog>');
	});

	it('tells the values of every chart as text, in a table below it', () => {
		// "Charts": a chart is one image, its tooltip is for a mouse; `ChartTable` has its values.
		const drawn = (source: string) => tags(source, 'Chart.Container').length;
		expect(
			offenders((source) =>
				drawn(source) > tags(source, 'ChartTable').length ? '<Chart.Container' : null
			)
		).toEqual([]);
		expect(Object.values(components).filter(drawn)).not.toEqual([]);
	});

	it('shows the owl only where a moment is rare: sign-in, not found, nothing waiting, no document', () => {
		expect(offenders((source) => line(source, /<Mascot\b/), { except: MASCOT })).toEqual([]);
		expect(
			offenders(
				(source) => tags(source, 'EmptyNote').find((tag) => /\bmascot\b/.test(tag)) ?? null,
				{ except: MASCOT_NOTES }
			)
		).toEqual([]);
	});

	it('pages back and forth with a pair of arrows only through Stepper, Pagination and DateInput', () => {
		// A list's pages (`Pagination`) and a calendar's months (`DateInput`) have their own; every
		// "2 von 31" with previous and next is a `Stepper` ("Stepper").
		const own = new Set([
			'/src/lib/components/Stepper.svelte',
			'/src/lib/components/Pagination.svelte',
			'/src/lib/components/DateInput.svelte'
		]);
		expect(
			offenders(
				(source) =>
					!/icons\/chevron-right['"]/.test(source) ? null : line(source, /icons\/chevron-left['"]/),
				{ except: own }
			)
		).toEqual([]);
	});

	it('ends a list that grows with LoadMore, which says when the next page did not load', () => {
		// "Lists", "Pages".
		expect(
			offenders((source) => line(source, /\bm\.load_more\(/), {
				except: ['/src/lib/components/LoadMore.svelte']
			})
		).toEqual([]);
	});

	it('leaves the width of a page to AppShell', () => {
		// "Page widths": the two widths stand in the shell alone, and only the documents ask for
		// the wide one.
		const DOCUMENTS = [
			'/src/routes/(app)/documents/+page.svelte',
			'/src/routes/(app)/documents/[id]/+page.svelte'
		];
		const SHELL = '/src/lib/components/AppShell.svelte';
		expect(
			offenders(classRule(/^(?:min-|max-)?w-(?:page|wide)$/), {
				except: [SHELL]
			})
		).toEqual([]);
		const marked = (source: string) =>
			elementsOf(source, 'div', 'section', 'form').some((node) =>
				attributesOf(node).some(({ name }) => name === 'data-wide' || name === 'data-roomy')
			);
		expect(
			offenders((source) => (marked(source) ? 'wide' : null), {
				except: DOCUMENTS,
				files: components
			})
		).toEqual([]);
		// The outermost elements of a page set no width of their own, nor do those of the component
		// that is the page. A form column inside may, and a snippet is no page.
		const WIDTH = /^(?:(?:min-|max-)?w-(?!full$|0$)|size-|mx-auto$|container$)/;
		const roots = (nodes: Node[]): Node[] =>
			nodes.flatMap((node) => {
				if (Array.isArray(node.attributes)) return [node];
				if (node.type === 'SnippetBlock') return [];
				return Object.values(node)
					.filter((part) => (part as Node | null)?.type === 'Fragment')
					.flatMap((part) => roots((part as Node).nodes as Node[]));
			});
		const width = (source: string): string | null => {
			for (const root of roots(treeOf(source).fragment.nodes as unknown as Node[])) {
				if (root.type === 'Component') {
					const path = new RegExp(`import ${root.name} from '#lib/([^']+)'`).exec(source)?.[1];
					const own = path && /Page|Rule/.test(path) && components[`/src/lib/${path}`];
					const found = own ? width(own) : null;
					if (found) return found;
				}
				if (!Array.isArray(root.attributes)) continue;
				const found = classesOf(root, source).find(({ core }) => WIDTH.test(core));
				if (found) return found.written;
			}
			return null;
		};
		expect(width('<div class="flex max-w-3xl flex-col"></div>')).toBe('max-w-3xl');
		expect(width('{#if ready}<div class="w-full sm:mx-auto"></div>{/if}')).toBe('sm:mx-auto');
		expect(width('<div class="flex w-full"><form class="max-w-3xl"></form></div>')).toBeNull();
		const pages = Object.fromEntries(
			Object.entries(components).filter(([path]) =>
				/\/routes\/\(app\)\/.*\+page\.svelte$/.test(path)
			)
		);
		expect(Object.keys(pages).length).toBeGreaterThan(20);
		expect(offenders(width, { files: pages })).toEqual([]);
	});

	it('takes the classes of a tone from tones.ts, never written by hand', () => {
		// "Colour roles": ground, edge, ring and text of a lane and of a note, with every variant.
		const tone = classRule(
			new RegExp(`${COLOURED}(?:lane-[\\w-]+|note(?:-foreground)?)(?![\\w-])`)
		);
		shows(
			tone,
			['text-lane-red-foreground', 'hover:bg-lane-green/40', 'sm:border-l-note-foreground'],
			['text-notebook', 'filing-note', 'text-muted-foreground']
		);
		expect(offenders(tone, { except: ['/src/lib/tones.ts'] })).toEqual([]);
	});
});
