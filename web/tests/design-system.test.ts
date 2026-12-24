// The rules of web/DESIGN.md that a machine can check, over every component and page: tokens
// only (no arbitrary font sizes, radii, shadows or palette colours), one page title, one table,
// the app's tooltips instead of the browser's, dialog widths by their size, icon buttons
// through `IconButton`, one way to view a document (the Beam), toggle chips only where each
// toggles on its own, one order on the master data tabs, tooltips through `ui/tooltip`, a run's
// progress in the selection bar, fields in the API's order, short lines under fields, a document's
// pages through `DocumentPages`, a topic chosen through the tag picker, a contact by searching, a
// described switch as `SwitchRow`, one height for fields, dates and times through `DateInput`,
// "Abbrechen" before the primary action, the owl only at its places, every component in
// COMPONENTS.md. An exception needs its line in DESIGN.md ("Exceptions") and here; the lists of
// exceptions may only shrink.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { parse } from 'svelte/compiler';
import { describe, expect, it } from 'vitest';
import de from '../messages/de.json';
import en from '../messages/en.json';
import index from '../COMPONENTS.md?raw';
import design from '../DESIGN.md?raw';
import thisFile from './design-system.test.ts?raw';
import { buttonVariants } from '../src/lib/components/ui/button/button.svelte';
import { OPERATIONS } from '../src/lib/token-rights.ts';

const sources = import.meta.glob<string>('/src/**/*.svelte', {
	query: '?raw',
	import: 'default',
	eager: true
});

// Scripts too, for rules about what code does rather than markup.
const scripts = import.meta.glob<string>(
	['/src/**/*.ts', '!/src/**/*.test.ts', '!/src/lib/paraglide/**'],
	{
		query: '?raw',
		import: 'default',
		eager: true
	}
);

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
		'/src/lib/components/ui/alert-dialog/alert-dialog-overlay.svelte',
		'/src/lib/components/ui/dialog/dialog-overlay.svelte',
		'/src/lib/components/ui/sheet/sheet-overlay.svelte'
	]),
	// Today from the browser's clock: a token's last day ends at midnight in the browser's time.
	browserToday: new Set(['/src/lib/components/TokensCard.svelte'])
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
	['/src/lib/tips.svelte.ts', 'Tab, which moves the focus']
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

/** The narrow filter panel and the lens editor beside it: their fields are 36 pixels high. */
const PANELS = new Set([
	'/src/lib/components/FilterPanel.svelte',
	'/src/lib/components/FactFilter.svelte',
	'/src/lib/components/LensEditor.svelte'
]);

/** Where a `Progress` stands (DESIGN.md, "Choosing many"): the selection bars of a run on many,
 * the summary of an upload, and the way to the classifier's next training. */
const PROGRESS = new Set([
	'/src/lib/components/DocumentsBulkBar.svelte',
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

const PALETTE =
	/\b(?:text|bg|border|ring|fill|stroke|outline|decoration|from|to|via)-(?:white|black|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)(?:-\d{2,3})?\b/;

/** The files that break a rule: each with the first offending line. */
function offenders(test: (source: string, path: string) => string | null): string[] {
	const found: string[] = [];
	for (const [path, source] of Object.entries(sources)) {
		const hit = test(source, path);
		if (hit !== null) found.push(`${path}: ${hit.trim().slice(0, 120)}`);
	}
	return found;
}

/** The first line of `source` that matches `pattern`, or null. */
function line(source: string, pattern: RegExp): string | null {
	return source.split('\n').find((text) => pattern.test(text)) ?? null;
}

interface Node {
	type?: string;
	name?: string;
	[key: string]: unknown;
}

/** The nodes of a tree of the Svelte parser that `pick` takes. */
function nodesOf(tree: unknown, pick: (node: Node) => boolean): Node[] {
	const found: Node[] = [];
	const visit = (value: unknown): void => {
		if (Array.isArray(value)) {
			value.forEach(visit);
			return;
		}
		if (!value || typeof value !== 'object') return;
		const node = value as Node;
		if (pick(node)) found.push(node);
		for (const [key, child] of Object.entries(node)) {
			if (key !== 'parent') visit(child);
		}
	};
	visit(tree);
	return found;
}

/** Whether `expression` is an object written out with the key `name` (`{ title: text }`), also
 * the one a rune holds (`$derived({ title })`). */
function objectWith(expression: Node | undefined, name: string): boolean {
	if (expression?.type === 'CallExpression') {
		return objectWith((expression.arguments as Node[])[0], name);
	}
	return (
		expression?.type === 'ObjectExpression' &&
		(expression.properties as Node[]).some((property) => {
			const key = property.key as Node | undefined;
			return key?.name === name || key?.value === name;
		})
	);
}

/** Whether the markup node `node` carries the attribute `name`: written on it (`title="…"`,
 * `{title}`), or spread on it with an object that has it, written there (`{...{ title }}`) or in
 * the script under one of the names `objects` (`{...hover}`). */
function carries(node: Node, name: string, objects = new Set<string>()): boolean {
	const attributes = Array.isArray(node.attributes) ? (node.attributes as Node[]) : [];
	return attributes.some((attribute) => {
		if (attribute.type === 'Attribute') return attribute.name === name;
		if (attribute.type !== 'SpreadAttribute') return false;
		const spread = attribute.expression as Node | undefined;
		return (
			objectWith(spread, name) || (spread?.type === 'Identifier' && objects.has(spread.name ?? ''))
		);
	});
}

/** Whether a component takes a `title` of its own (`let { title } = $props()`), which it shows
 * as text: on any other a `title` falls through its rest props to an element. */
function takesTitle(source: string): boolean {
	const instance = parse(source, { modern: true }).instance?.content;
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
	Object.entries(sources)
		.filter(([, source]) => takesTitle(source))
		.map(([path]) => path.slice(path.lastIndexOf('/') + 1, -'.svelte'.length))
);

/** The native titles of a file's markup: on an element, or on a component that hands it to one
 * (a namespaced one like `Table.Cell` always does, and so may the one `<svelte:component>`
 * stands for), written as an attribute or spread with an object of the markup or the script;
 * and the `<title>` of an SVG, which is its tooltip (in `<svelte:head>` it is the page's, and
 * another kind of node). */
function nativeTitles(source: string): string[] {
	const tree = parse(source, { modern: true });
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

/** The opening tags of `name` (`<Button ...>`, across lines). */
function tags(source: string, name: string): string[] {
	const found: string[] = [];
	const pattern = new RegExp(`<${name.replace('.', '\\.')}\\b`, 'g');
	for (const match of source.matchAll(pattern)) {
		let depth = 0;
		let end = match.index + match[0].length;
		for (; end < source.length; end++) {
			const char = source[end];
			if (char === '{') depth++;
			else if (char === '}') depth--;
			else if (char === '>' && depth === 0) break;
		}
		found.push(source.slice(match.index, end + 1));
	}
	return found;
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

describe('the design system (web/DESIGN.md)', () => {
	it('takes font sizes from the type scale only', () => {
		// Neither an arbitrary size nor a step of Tailwind's beyond the scale (`text-xl` and up).
		const outside = /\btext-(?:\[\d[\d.]*(?:px|rem|em)\]|xl|[2-9]xl)\b/;
		expect(
			offenders((source, path) => (EXCEPTIONS.fontSize.has(path) ? null : line(source, outside)))
		).toEqual([]);
	});

	it('takes radii from the tokens only', () => {
		expect(offenders((source) => line(source, /\brounded-(?:3xl|4xl|\[)/))).toEqual([]);
	});

	it('uses only the radii DESIGN.md gives a role', async () => {
		const design = (await import('../DESIGN.md?raw')).default;
		const table = design.slice(
			design.indexOf('## Radius, borders, shadows'),
			design.indexOf('All radii come from')
		);
		const named = new Set([...table.matchAll(/`rounded-([a-z0-9]+)`/g)].map((match) => match[1]));
		expect([...named].toSorted()).toEqual(['2xl', 'full', 'lg', 'md', 'sm', 'xl', 'xs']);
		const without = ['xs', 'sm', 'md', 'lg', 'xl', '2xl', '3xl', '4xl', 'full'].filter(
			(step) => !named.has(step)
		);
		const outside = new RegExp(`\\brounded(?:-[trblse]{1,2})?-(?:${without.join('|')})\\b`);
		expect(offenders((source) => line(source, outside))).toEqual([]);
	});

	it('takes shadows from the tokens only, and the few DESIGN.md names', () => {
		expect(offenders((source) => line(source, /\bshadow-\[/))).toEqual([]);
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/') || POPOVERS.has(path) || SHADOWS.has(path)
					? null
					: line(source, /\bshadow-(?:xs|sm|md|lg|xl|2xl)\b/)
			)
		).toEqual([]);
	});

	it('moves only where motion is wanted: spins, pulses, turns and what opens are motion-safe', () => {
		// DESIGN.md, "Motion"; the shadcn primitives in ui/ too.
		const spins = /(?<![\w:-])animate-(?:spin|pulse|ping|bounce)\b/;
		// A turn may instead be stopped for reduced motion in the same string.
		const turns = /(?<![\w:-])transition-transform\b(?![^'"\n]*motion-reduce:transition-none)/;
		// What opens (a dialog, a sheet, a menu, a popover) may fade in any case; it grows or
		// slides in only where motion is wanted.
		const enters =
			/(?<![\w:-])(?:data-\[[^\]\s]*\]:)*(?:zoom-(?:in|out)|slide-(?:in-from|out-to))-/;
		expect(enters.test('data-[state=open]:zoom-in-95')).toBe(true);
		expect(enters.test('data-[side=left]:data-[state=open]:slide-in-from-left-10')).toBe(true);
		expect(enters.test('motion-safe:data-[state=open]:zoom-in-95')).toBe(false);
		expect(enters.test('data-[state=open]:fade-in-0')).toBe(false);
		const moves = (source: string) =>
			line(source, spins) ?? line(source, turns) ?? line(source, enters);
		const found = offenders(moves);
		for (const [path, source] of Object.entries(scripts)) {
			const hit = moves(source);
			if (hit !== null) found.push(`${path}: ${hit.trim().slice(0, 120)}`);
		}
		expect(found).toEqual([]);
	});

	it('sticks things only below the header, at its offsets', () => {
		// DESIGN.md, "Sticky heads": right below it, on the line of the tools, with room, or
		// where the page says for the title of a group; the header itself at the top.
		const offsets = new Set(['16', '18', '20', '(--group-top)']);
		const sticky = /\bsticky\b[^'"`\n]*?(?<![\w-])top-([\w()-]+)/g;
		expect(
			offenders((source, path) => {
				for (const match of source.matchAll(sticky)) {
					const header = match[1] === '0' && path === '/src/lib/components/AppShell.svelte';
					if (!header && !offsets.has(match[1])) return match[0];
				}
				return null;
			})
		).toEqual([]);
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
		expect(
			offenders((source, path) => (EXCEPTIONS.palette.has(path) ? null : line(source, PALETTE)))
		).toEqual([]);
	});

	it('has one page title: <h1> only in PageTitle', () => {
		expect(
			offenders((source, path) =>
				path.endsWith('/page/PageTitle.svelte') ? null : line(source, /(?<!`)<h1[\s>]/)
			)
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
		expect(offenders((source) => nativeTitles(source)[0] ?? null)).toEqual([]);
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
			offenders((source, path) =>
				path.endsWith('/PickerShell.svelte') || !source.includes('<Command.Root')
					? null
					: line(source, /<Popover\.(?:Root|Content)\b/)
			)
		).toEqual([]);
	});

	it('asks what a change does in one window, ChangeDialog', () => {
		expect(
			offenders((source, path) =>
				path.endsWith('/ChangeDialog.svelte') ? null : line(source, /\bm\.dryrun_title\(/)
			)
		).toEqual([]);
	});

	it('sizes dialogs by their size, not by a width of their own', () => {
		expect(
			offenders((source) => {
				const tagged = ['Dialog.Content', 'AlertDialog.Content', 'FormDialog'].flatMap((name) =>
					tags(source, name)
				);
				return tagged.find((tag) => /\bmax-w-(?!none\b)/.test(tag)) ?? null;
			})
		).toEqual([]);
	});

	it('places every dialog by its top line, not by a place or a height of its own', () => {
		// DESIGN.md, "Dialogs, sheets, editors": the base components fix the top from `sm` on.
		const bases = [
			'/src/lib/components/ui/dialog/dialog-content.svelte',
			'/src/lib/components/ui/alert-dialog/alert-dialog-content.svelte'
		];
		const look = scripts['/src/lib/components/ui/layer-look.ts'];
		expect(look).toContain('sm:top-(--dialog-top)');
		expect(look).toContain('sm:max-h-(--dialog-max-height)');
		for (const path of bases) expect(sources[path]).toContain('DIALOG_PANEL');
		const own = /(?<![\w:-])(?:sm:)?(?:top-|-?translate-y-|max-h-)|\d+d?vh\b/;
		expect(
			offenders((source, path) => {
				if (bases.includes(path)) return null;
				const tagged = ['Dialog.Content', 'AlertDialog.Content'].flatMap((name) =>
					tags(source, name)
				);
				// A fixed height stops at the dialog's reach, not at the window's edge.
				return tagged.find((tag) => own.test(tag)) ?? line(source, /\bh-\[min\([^\]]*100dvh/);
			})
		).toEqual([]);
	});

	it('shows the eye only where a click shows a document in the Beam', () => {
		expect(
			offenders((source, path) => (EYE.has(path) ? null : line(source, /icons\/scan-eye['"]/)))
		).toEqual([]);
	});

	it('opens a document directly only from a card of a list or from the Beam', () => {
		expect(
			offenders((source, path) => (DOCUMENT_LINKS.has(path) ? null : line(source, DOCUMENT_LINK)))
		).toEqual([]);
	});

	it('toggles chips on their own only where several or none may be chosen', () => {
		expect(
			offenders((source, path) =>
				TOGGLE_CHIPS.has(path)
					? null
					: ([...tags(source, 'Chip'), ...tags(source, 'TagChip')].find((tag) =>
							/\spressed\b/.test(tag)
						) ?? null)
			)
		).toEqual([]);
	});

	it('pages the contacts, the types and the fields, and sorts the first two in one menu', () => {
		// DESIGN.md, "Master data tabs": a page at a time through `MasterPages`; the tags whole.
		for (const panel of ['MasterDataList', 'FieldsPanel']) {
			expect(sources[`/src/lib/components/${panel}.svelte`]).toContain('<MasterPages');
			// A contact's row, a type's and a field's line up as one: one component.
			expect(tags(sources[`/src/lib/components/${panel}.svelte`], 'MasterItemRow')).toHaveLength(1);
		}
		expect(sources['/src/lib/components/TagsPanel.svelte']).not.toContain('<MasterPages');
		expect(tags(sources[MASTER_PAGE], 'SortMenu')).toHaveLength(1);
		expect(tags(sources['/src/lib/components/MasterItemRow.svelte'], 'MasterRow')).toEqual([
			expect.stringMatching(/\scolumns\b/)
		]);
	});

	it('draws a type at the start of its row as TypeAvatar, round as a contact’s avatar', () => {
		// A tile around a type's icon is TypeAvatar's alone (DESIGN.md, "Master data tabs").
		expect(sources['/src/lib/components/MasterDataList.svelte']).toContain('<TypeAvatar');
		expect(
			offenders((source, path) =>
				path.endsWith('/TypeAvatar.svelte') || !source.includes('<TypeIcon')
					? null
					: line(source, /place-items-center[^"'`]*rounded-|rounded-[^"'`]*place-items-center/)
			)
		).toEqual([]);
	});

	it('shows a tile of the overview as its number and badges, two to a row on the phone', () => {
		// DESIGN.md, "Overview tiles": no line of detail under them.
		expect(
			offenders((source, path) =>
				/\/components\/overview\/\w+Tile\.svelte$/.test(path) ? line(source, /text-meta/) : null
			)
		).toEqual([]);
		const page = sources['/src/routes/(app)/+page.svelte'];
		expect(snippets(page, 'actions').join('')).toContain('PAGES.documents');
		// Two to a row on the phone, an odd last one across it, each tile the way there.
		expect(page).toContain("'grid grid-cols-2 ");
		expect(page).toContain('max-lg:[&>:last-child:nth-child(odd)]:col-span-2');
		const tile = sources['/src/lib/components/overview/Tile.svelte'];
		expect(tile).toContain('max-sm:absolute max-sm:inset-0');
		expect(tile).toMatch(/<ChevronRight\b[^>]*\bsm:hidden/);
	});

	it('shows every master data tab as tabs, search, its filter row and its list', () => {
		const page = sources[MASTER_PAGE];
		const at = (name: string) => page.indexOf(`<${name}`);
		expect(at('TabBar')).toBeGreaterThan(-1);
		expect(at('SearchField')).toBeGreaterThan(at('TabBar'));
		for (const panel of MASTER_PANELS) expect(at(panel)).toBeGreaterThan(at('SearchField'));
		// A panel starts with its filter row or its list: no text between the search and them.
		expect(
			MASTER_PANELS.flatMap((panel) => {
				const path = `/src/lib/components/${panel}.svelte`;
				const markup = sources[path].split('</script>').at(-1)!;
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

	it('builds tooltips with ui/tooltip, which shows one at a time and none on a returned focus', () => {
		expect(
			offenders((source, path) =>
				path.startsWith('/src/lib/components/ui/tooltip/')
					? null
					: line(source, /\bTooltip\b[^;]*from 'bits-ui'/)
			)
		).toEqual([]);
	});

	it('draws icon buttons with IconButton (a label, a tooltip, no round shape)', () => {
		expect(
			offenders((source, path) => {
				if (path.includes('/components/ui/') || path.endsWith('/IconButton.svelte')) return null;
				// Also a trigger or link drawn by `buttonVariants` with an icon size.
				return (
					tags(source, 'Button').find((tag) => /size="icon/.test(tag)) ??
					line(source, /buttonVariants\(\{[^}]*\bsize:[^,}]*'icon/)
				);
			})
		).toEqual([]);
	});

	it('shows the jobs first on the page "System", the maintenance as their dialog for who manages the system', () => {
		// DESIGN.md, "System page".
		expect(scripts['/src/lib/system.ts']).toMatch(
			/SYSTEM_TABS = \[\s*'jobs',\s*'automation',\s*'classifier',\s*'search',\s*'intake',\s*'configuration'\s*\]/
		);
		expect(sources['/src/lib/components/system/JobsTab.svelte']).toMatch(
			/\{#if session\.may\('manage:system'\)\}\s*<MaintenanceDialog\b/
		);
		expect(Object.keys(sources).some((path) => path.endsWith('/MaintenanceTab.svelte'))).toBe(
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
		expect(line(sources['/src/lib/components/AssignmentList.svelte'], byName)).toBeNull();
		const found = offenders((source) => line(source, sorted));
		for (const [path, source] of Object.entries(scripts)) {
			const hit = line(source, sorted);
			if (hit !== null) found.push(`${path}: ${hit.trim().slice(0, 120)}`);
		}
		expect(found).toEqual([]);
	});

	it('gives the Beam no shadow, which Safari paints black at another zoom', () => {
		const beam = sources['/src/lib/components/Beam.svelte'];
		// Its attributes hold arrow functions (`=>`): up to its own class, not to the first `>`.
		expect(beam).toMatch(/<Sheet\.Content\b[\s\S]*?\sclass="[^"]*\bshadow-none\b/);
	});

	it('searches in SearchField only, as high as every field', () => {
		// The header, the documents page, pickers and lists alike (DESIGN.md, "Fields"): one look,
		// one height, one text size.
		expect(
			offenders((source, path) =>
				!path.endsWith('/SearchField.svelte') && /\stype="search"/.test(source)
					? 'type="search"'
					: null
			)
		).toEqual([]);
		const field = sources['/src/lib/components/SearchField.svelte'];
		expect(field).toMatch(/size === 'sm' \? 'h-9\b[^']*' : cn\(FIELD_HEIGHT\b/);
		expect(field).toMatch(/\btext-base\b[^"]*\bsm:text-sm\b/);
	});

	it('keeps a label with help as high as one without', () => {
		const hint = sources['/src/lib/components/InfoHint.svelte'];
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
			offenders((source, path) => {
				if (path.endsWith('/DocumentPages.svelte')) return null;
				return line(source, path === beam ? /<PdfViewer\b/ : /<(PdfViewer|PageImages)\b/);
			})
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

	it('chooses a contact by searching, never from a plain Select', () => {
		// One of many by searching (DESIGN.md, "Fields"): a select of contacts names them in its
		// label, its options or the variables that hold them.
		expect(
			offenders((source) => tags(source, 'Select').find((tag) => /contact/i.test(tag)) ?? null)
		).toEqual([]);
	});

	it('lets a name take its whole row only in a ListRow', () => {
		// A card in a column of cards (DESIGN.md, "Lists"). The access tokens are rows inside one
		// card, with an arrow and no controls of their own.
		const OWN = ['/ListRow.svelte', '/TokensCard.svelte'];
		expect(
			offenders((source, path) =>
				OWN.some((own) => path.endsWith(own)) ? null : line(source, /after:absolute after:inset-0/)
			)
		).toEqual([]);
	});

	it('describes a switch only in a SwitchRow', () => {
		// A switch with a line that says what it does is a row of its own (DESIGN.md, "Fields"): its
		// label, the line, the info button, the switch at the end.
		expect(
			offenders((source, path) =>
				path.endsWith('/SwitchRow.svelte')
					? null
					: (tags(source, 'Switch').find((tag) => /aria-describedby/.test(tag)) ?? null)
			)
		).toEqual([]);
	});

	it('keeps every field at one height, lower only in the narrow filter panel', () => {
		const field = /<(?:Select|Input|SearchSelect|DateInput|Textarea)\b[\s\S]*?\/>/g;
		// `class="h-9"` and `class={cn('h-9 …')}` alike.
		const height = (element: string) => /\sclass=(?:"[^"]*|\{[^}]*)\b(h-\d+)\b/.exec(element)?.[1];
		expect(
			offenders((source, path) => {
				if (EXCEPTIONS.fieldHeight.has(path) || path.includes('/components/ui/')) return null;
				// A raw field with a type of its own; a file, a search or a hidden one is no field of
				// a form, and the draft of ChipInput (no type) is a chip.
				const raw = tags(source, 'input').filter((tag) =>
					/\stype="(?!file|search|hidden)/.test(tag)
				);
				// A `SearchField` may hold an `end`, so only its own tag counts.
				const searches = tags(source, 'SearchField');
				for (const element of [
					...[...source.matchAll(field)].map(([match]) => match),
					...searches,
					...raw
				]) {
					const found = height(element);
					// A raw field takes the one height by hand; a component field has it already.
					const one = found === 'h-11' && element.startsWith('<input');
					if (found !== undefined && !one && !(found === 'h-9' && PANELS.has(path)))
						return `${element.split('\n')[0]} (${found})`;
				}
				return null;
			})
		).toEqual([]);
	});

	it('draws a box of tone only as an Alert', () => {
		// A hint with a tone, its radius and its padding: `ui/alert` (DESIGN.md, "Alerts"); the
		// yellow card of what waits for an answer is `Card tone="open"` ("Cards"). Every string
		// of classes counts, also one inside an expression, and padding on all sides at once.
		const classes = /"[^"\n]*"|'[^'\n]*'/g;
		const tone = /\bbg-(?:lane-yellow|lane-red|note)\b/;
		const box = (value: string) =>
			/\brounded-(?:lg|xl|2xl)\b/.test(value) &&
			(/\bp-\d/.test(value) || (/\bpx-\d/.test(value) && /\bpy-\d/.test(value)));
		expect(box('rounded-2xl border bg-lane-yellow/25 p-4')).toBe(true);
		expect(box('rounded-lg bg-note px-3 py-2')).toBe(true);
		expect(box('rounded-full bg-lane-yellow px-2')).toBe(false);
		expect(
			offenders((source, path) => {
				if (path.includes('/components/ui/')) return null;
				return (
					[...source.matchAll(classes)]
						.map(([found]) => found)
						.find((found) => tone.test(found) && box(found)) ?? null
				);
			})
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
			offenders((source, path) =>
				path.endsWith('/rules/TitlePatternBadge.svelte') ? null : (inside.exec(source)?.[0] ?? null)
			)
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
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path]) => path !== '/src/routes/(app)/dev/components/+page.svelte')
				.map(([path, source]) => [path, raw(source)])
				.filter(([, found]) => found !== null)
		).toEqual([]);
	});

	it('leaves the checking of a form to the API, not to the browser', () => {
		// Every form says `novalidate`, also one without a field the browser would check yet, and the
		// API's reason shows.
		const unchecked = (source: string) =>
			nodesOf(
				parse(source, { modern: true }).fragment,
				(node) =>
					node.type === 'RegularElement' && node.name === 'form' && !carries(node, 'novalidate')
			).map(() => '<form> without novalidate');
		expect(offenders((source) => unchecked(source)[0] ?? null)).toEqual([]);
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
		expect(sources['/src/lib/components/ui/command/command-input.svelte']).toMatch(
			/aria-controls=\{list\}/
		);
		expect(sources['/src/lib/components/Select.svelte']).toMatch(/aria-controls=\{listId\}/);
	});

	it('keeps state and focus visible in a contrast theme, by edges and outlines', () => {
		// "Principles" 4, with `forced-colors` (a contrast theme of the system): what tells a state
		// by its ground alone has an edge, also a transparent one, and what shows the focus by a
		// ring keeps the outline for that theme (`outline-hidden`, never `outline-none`).
		const knob = sources['/src/lib/components/ui/switch/switch.svelte'];
		expect(knob).toMatch(/block rounded-full border border-transparent bg-background/);
		const box = sources['/src/lib/components/ui/choice/choice-box.svelte'];
		expect(box).toMatch(/checked:before:border-3 checked:before:border-primary-foreground/);
		expect(box).not.toMatch(/checked:before:bg-primary-foreground/);
		expect(sources['/src/lib/components/Segmented.svelte']).toMatch(
			/data-pill[\s\S]*?rounded-full border border-transparent bg-card/
		);
		for (const path of [
			'/src/lib/components/ui/switch/switch.svelte',
			'/src/lib/components/ui/choice/choice-box.svelte'
		]) {
			expect(sources[path]).toContain('focus-visible:outline-hidden');
			expect(sources[path]).not.toMatch(/(?<![\w:-])outline-none\b/);
		}
		// The account's button in the header.
		expect(sources['/src/lib/components/AppShell.svelte']).toMatch(
			/rounded-full bg-primary[^"]*focus-visible:ring-3[^"]*focus-visible:outline-hidden/
		);
	});

	it('asks in one place whether a script may move things', () => {
		// "Motion": who asked for less motion gets a place at once. A scroll that code starts
		// takes its behavior from `lib/motion.ts`; nobody writes `smooth` or asks the system.
		const own = /behavior:\s*'smooth'|\? 'smooth'|prefers-reduced-motion/;
		expect(own.test("el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })")).toBe(true);
		expect(own.test('window.scrollTo({ top: 0, behavior: scrollBehavior() })')).toBe(false);
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => path !== '/src/lib/motion.ts' && own.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('writes a moment through formatMoment', () => {
		// "Formats": one way each. Nobody builds a date with a time of their own.
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => path !== '/src/lib/i18n.ts' && /\btimeStyle\b/.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('writes a percent through formatPercent', () => {
		// "Formats": one way each. A percent is "87 %" in German, "87%" in English, never typed
		// as `${…} %`.
		const own = /\$\{[^}]*\} %/;
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => path !== '/src/lib/i18n.ts' && own.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('writes a list through formatList', () => {
		// "Formats": one way each. A list of names is "A, B und C" in the user's language.
		const own = /new Intl\.ListFormat\(/;
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => path !== '/src/lib/i18n.ts' && own.test(source))
				.map(([path]) => path)
		).toEqual([]);
		// The texts of the filing name people, those of the filters values and groups: no list of
		// them joined by hand.
		const listing =
			/\/(?:filing|filters|filter-[\w-]+|suggestions|period-label)\.ts$|\/(?:Filter\w+|ActiveFilters|ChosenFilterChip|PeriodFacet)\.svelte$/;
		const named = [...Object.entries(sources), ...Object.entries(scripts)].filter(([path]) =>
			listing.test(path)
		);
		expect(named.map(([path]) => path)).toContain('/src/lib/components/FilterPanel.svelte');
		expect(named.map(([path]) => path)).toContain('/src/lib/filing.ts');
		expect(
			named.filter(([, source]) => /\.join\(', '\)/.test(source)).map(([path]) => path)
		).toEqual([]);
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
		const all: Record<string, string> = { ...sources, ...scripts };
		expect(
			Object.entries(all)
				.filter(([path]) => path !== '/src/lib/shortcuts.ts' && !OWN_KEYS.has(path))
				.map(([path, source]) => [path, own(source)])
				.filter(([, hit]) => hit !== null)
		).toEqual([]);
		// Each of them still has keys of its own; one that no longer has leaves the list.
		expect([...OWN_KEYS.keys()].filter((path) => own(all[path] ?? '') === null)).toEqual([]);
	});

	it('shows in the living style guide every component DESIGN.md names', () => {
		// "Living style guide": `/dev/components` shows every component; one DESIGN.md names in
		// backticks and that has its file in `lib/components` is imported there, or listed.
		// A name stands bare or with its folder (`document/HiddenBanner`).
		const named = new Set(
			[...design.matchAll(/`(?:[a-z]+\/)?([A-Z][A-Za-z]+)`/g)].map(([, name]) => name)
		);
		const files = new Set(
			Object.keys(sources)
				.filter(
					(path) => path.startsWith('/src/lib/components/') && !path.includes('/components/ui/')
				)
				.map((path) => path.slice(path.lastIndexOf('/') + 1, -'.svelte'.length))
		);
		const page = sources['/src/routes/(app)/dev/components/+page.svelte'];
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
		const components = new Set(
			Object.keys(sources)
				.filter((path) => path.startsWith('/src/lib/components/'))
				.map((path) => path.slice('/src/lib/components/'.length, -'.svelte'.length))
				.map((name) => (name.startsWith('ui/') ? name.split('/').slice(0, 2).join('/') : name))
		);
		expect(listed.filter((name, at) => listed.indexOf(name) !== at)).toEqual([]);
		expect([...components].filter((name) => !listed.includes(name)).sort()).toEqual([]);
		expect(listed.filter((name) => !components.has(name))).toEqual([]);
		// Each line names the section of DESIGN.md that says how its component looks.
		const slug = (heading: string) =>
			heading
				.toLowerCase()
				.replace(/[^\p{L}\p{N}\s_-]/gu, '')
				.replace(/ /g, '-');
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

	it('says on every detail page that its address names nothing, without a retry', () => {
		// "States": not found is a `LoadProblem` with the way back, in the page's words. A page below
		// a parameter loads through `describeLoad` (the rule pages through `RuleLoader`, those of a
		// channel rule in their component, the pages of a folder, of a mailbox and of a webhook
		// through `ChannelPage`, the webhook's editor through its `ChannelLoader`), the document's
		// page says it itself.
		const own = new Set(['/src/routes/(app)/documents/[id]/+page.svelte']);
		const through =
			/\bdescribeLoad\(|\bnew RuleLoader\b|\bnew Channel(?:Page|Loader)\b|<ChannelRule(?:Page|Detail|Apply)\b/;
		expect(
			Object.entries(sources)
				.filter(([path]) => /^\/src\/routes\/.*\[[^\]]+\].*\/\+page\.svelte$/.test(path))
				.filter(([path, source]) => !own.has(path) && !through.test(source))
				.map(([path]) => path)
		).toEqual([]);
		for (const name of ['ChannelRulePage', 'ChannelRuleDetail', 'ChannelRuleApply']) {
			expect(sources[`/src/lib/components/rules/${name}.svelte`]).toMatch(/\bnew RuleLoader\b/);
		}
		expect(scripts['/src/lib/channel-page.svelte.ts']).toMatch(/\bdescribeLoad\(/);
		// And no retry beside it that ignores what the loader found.
		expect(offenders((source) => line(source, /onretry=\{\(\) => loader\.retry\(\)\}/))).toEqual(
			[]
		);
	});

	it('keeps no part of a primitive that nobody uses', () => {
		// DESIGN.md, "Living style guide": what `ui/` offers is in use and shown there. A part is
		// what an `index.ts` exports under its names; it counts as used when a file reaches one
		// of them, through the namespace (`Card.Title`) or by name (`{ Button }`).
		const all = { ...sources, ...scripts };
		const names = (block: string) =>
			block
				.split(',')
				.map((part) => part.replace(/\/\/.*/, '').trim())
				.filter((part) => part && !part.startsWith('type '))
				.map((part) => /^(\w+)(?: as (\w+))?$/.exec(part))
				.filter((hit) => hit !== null)
				.map((hit) => ({ part: hit[1], name: hit[2] ?? hit[1] }));
		const unused = Object.entries(scripts)
			.filter(([path]) => /^\/src\/lib\/components\/ui\/[^/]+\/index\.ts$/.test(path))
			.flatMap(([index, source]) => {
				const folder = index.slice(0, index.lastIndexOf('/'));
				const kind = folder.slice(folder.lastIndexOf('/') + 1);
				const from = `'[^']*ui/${kind}(?:/index\\.(?:ts|js))?'`;
				const used = new Set<string>();
				for (const [path, text] of Object.entries(all)) {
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

	it('draws no box by hand in a tab of the system page', () => {
		// "Cards": a figure with its word is `StatTile`, every other box a `Card`.
		const classes = /"[^"\n]*"|'[^'\n]*'/g;
		const box = (value: string) =>
			/\brounded-(?:lg|xl|2xl)\b/.test(value) &&
			(/\bp-\d/.test(value) || (/\bpx-\d/.test(value) && /\bpy-\d/.test(value)));
		expect(box('flex flex-col gap-0.5 rounded-xl bg-surface px-3.5 py-3')).toBe(true);
		expect(box('flex flex-col gap-1 rounded-xl border p-4')).toBe(true);
		expect(box('h-3 overflow-hidden rounded-full bg-muted')).toBe(false);
		expect(
			offenders((source, path) =>
				path.includes('/components/system/')
					? ([...source.matchAll(classes)].map(([found]) => found).find(box) ?? null)
					: null
			)
		).toEqual([]);
		// The tiles are cards: no `cardVariants` on a `div` there either.
		expect(
			offenders((source, path) =>
				path.includes('/components/system/') ? line(source, /cardVariants\(/) : null
			)
		).toEqual([]);
	});

	it('draws a lane with LaneBadge, never with a bare badge in its tone', () => {
		// "Badges": a lane is its icon and its word; `LaneBadge` alone hands a lane to `Badge`.
		const bare = /<Badge\b[^>]*\bvariant=\{[^}]*\blane\b[^}]*\}/i;
		expect(
			offenders((source, path) =>
				path.endsWith('/components/LaneBadge.svelte') ? null : (bare.exec(source)?.[0] ?? null)
			)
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
		expect(
			offenders((source, path) => (SMALL.has(path) ? null : line(source, /data-small-target/)))
		).toEqual([]);
		for (const path of SMALL) expect(sources[path]).toContain('data-small-target');
	});

	it('takes the address of a page from the one module of addresses', () => {
		// What a page writes into a link another reads: both stand in `lib/addresses.ts`.
		const written =
			/BASE\}\/(?:inbox|documents|rules|webhooks|system|settings|admin)\b|['"]\?tab=|`\?tab=\$\{/;
		const elsewhere = Object.entries({ ...sources, ...scripts })
			.filter(([path]) => path !== '/src/lib/addresses.ts' && !path.endsWith('.test.ts'))
			.filter(([, source]) => written.test(source))
			.map(([path]) => path);
		expect(elsewhere).toEqual([]);
	});

	it('sets an inline style only where DESIGN.md names the file', () => {
		// Classes carry the look; a style of its own is for a size or a place that comes from
		// data (DESIGN.md, "Exceptions").
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/') || EXCEPTIONS.inlineStyle.has(path)
					? null
					: line(source, INLINE_STYLE)
			)
		).toEqual([]);
	});

	it('writes a colour as a value only where DESIGN.md names the file', () => {
		const all = { ...sources, ...scripts };
		expect(
			Object.entries(all)
				.filter(([path, source]) => !EXCEPTIONS.colourValue.has(path) && COLOUR_VALUE.test(source))
				.map(([path]) => path)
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
		const classes = /\sclass=(?:"[^"]*"|\{[^}]*\})/g;
		const empty = (value: string) =>
			/\bborder-dashed\b/.test(value) &&
			/\brounded-(?:xl|2xl)\b/.test(value) &&
			/\btext-muted-foreground\b/.test(value);
		expect(
			offenders((source, path) =>
				path.endsWith('/EmptyNote.svelte')
					? null
					: ([...source.matchAll(classes)].map(([found]) => found).find(empty) ?? null)
			)
		).toEqual([]);
	});

	it('says that a card or list holds nothing only with EmptyNote', () => {
		// A paragraph of muted words with its own measure and grade at every place (DESIGN.md,
		// "States"): in a dense card it is `EmptyNote size="line"`. What stands here is no empty
		// card: a search inside a picker that found nothing, and a value that reads "none". This
		// list may only shrink.
		const OTHER: ReadonlySet<string> = new Set([
			'assignment_none_found',
			'icon_search_none',
			'pick_document_empty',
			'lens_filter_none',
			'signal_none',
			'summary_neighbours_none'
		]);
		const paragraph =
			/<p\b[^>]*\bclass="[^"]*\btext-muted-foreground\b[^"]*"[^>]*>\s*\{m\.(\w+)\([^<]*\)\}\s*<\/p>/g;
		const nothing = /(?:^|_)(?:none|empty|nothing)(?:_|$)/;
		expect(
			offenders(
				(source) =>
					[...source.matchAll(paragraph)].find(
						([, key]) => nothing.test(key) && !OTHER.has(key)
					)?.[0] ?? null
			)
		).toEqual([]);
	});

	it('draws a card of a choice only as ChoiceCard', () => {
		// A radio alone is the start of a card (DESIGN.md, "Checkboxes, radios, switches"): one
		// look for chosen, a border and the panel, no ring.
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/') || path.endsWith('/ChoiceCard.svelte')
					? null
					: (tags(source, 'ChoiceBox').find((tag) => /\stype="radio"/.test(tag)) ?? null)
			)
		).toEqual([]);
	});

	it('draws a chip only as Chip or TagChip', () => {
		// A pill of 24 or 32 pixels as a link or a label (DESIGN.md, "Chips").
		const pill = (tag: string) =>
			/\brounded-full\b/.test(tag) && /\bh-(?:6|8)\b/.test(tag) && /\bpx-(?:2|3)\b/.test(tag);
		expect(
			offenders((source, path) =>
				path.includes('/components/ui/') || /\/(?:Tag)?Chip\.svelte$/.test(path)
					? null
					: ([...tags(source, 'a'), ...tags(source, 'span')].find(pill) ?? null)
			)
		).toEqual([]);
	});

	it('greys what is disabled at one strength, half', () => {
		// DESIGN.md, "Components": `disabled:`, `data-disabled:`, `has-disabled:` and the like
		// dim to `opacity-50` only, in the primitives as in the app's components; `opacity-100`
		// takes a box's own greying back where its frame greys it whole (`Choice`, `ChoiceCard`).
		const greyed = /disabled[^\s'"`:]*:opacity-([^\s'"`]+)/g;
		// So does a class that a condition on being disabled adds, not only a variant:
		// `disabled && '… opacity-50'`, `isDisabled ? '… opacity-50' : …`,
		// `class:opacity-50={disabled}`. Not `!disabled`, nor a condition by another name, of
		// which no pattern can tell whether it means disabled.
		const condition = /(?<![!\w.$])[\w.$]*disabled\w*\s*(?:&&|\?)\s*(['"`])((?:(?!\1).)*)\1/gis;
		const plain = /(?:^|\s)opacity-([^\s'"`]+)/g;
		const directive = /class:opacity-([^\s=]+)=\{\s*[\w.$]*disabled\w*\s*\}/gi;
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)].flatMap(([path, source]) => [
				...[...source.matchAll(greyed)]
					.filter(([, strength]) => strength !== '50' && strength !== '100')
					.map(([found]) => `${path}: ${found}`),
				...[...source.matchAll(condition)].flatMap(([found, , classes]) =>
					[...classes.matchAll(plain)]
						.filter(([, strength]) => strength !== '50')
						.map(() => `${path}: ${found}`)
				),
				...[...source.matchAll(directive)]
					.filter(([, strength]) => strength !== '50')
					.map(([found]) => `${path}: ${found}`)
			])
		).toEqual([]);
	});

	it('places the focus once an entry is deleted', () => {
		// "Destructive actions": `without` (`lib/entries.ts`) takes the deleted row out, and the
		// focus goes with it. Where the button of a new entry stands elsewhere, that place does it.
		const MASTER_DATA = '/src/routes/(app)/admin/master-data/+page.svelte';
		const PLACED_IN: Record<string, string> = {
			'/src/lib/tokens.svelte.ts': '/src/lib/components/TokensCard.svelte',
			'/src/lib/channel-list.svelte.ts': '/src/lib/components/system/IntakeTab.svelte',
			'/src/lib/components/MasterDataList.svelte': MASTER_DATA,
			'/src/lib/components/FieldsPanel.svelte': MASTER_DATA,
			'/src/lib/components/TagsPanel.svelte': MASTER_DATA
		};
		const takers = Object.entries({ ...sources, ...scripts }).filter(([, source]) =>
			/import \{[^}]*\bwithout\b[^}]*\} from '#lib\/entries\.ts'/.test(source)
		);
		expect(takers.length).toBeGreaterThanOrEqual(10);
		for (const [path] of takers) {
			expect(sources[PLACED_IN[path] ?? path], path).toMatch(/\bfocusAfterDelete\(/);
		}
		// So does a component that asks before it deletes something, also where the API answers what
		// is left; but for these.
		const ELSEWHERE = [
			// The page goes with its entry.
			'/src/lib/components/document/TrashBanner.svelte',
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
			Object.entries(sources)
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
			offenders((source, path) =>
				path.endsWith('/PhoneEditorBar.svelte') ? null : line(source, /grid-cols-\[1fr_auto_1fr\]/)
			)
		).toEqual([]);
	});

	it('draws a chip of a tag and an eyebrow only through their components', () => {
		// "Chips": a tag, topic or group is a `TagChip`, which alone reads `chipLook()` (a search
		// marks its letters in the name through the chip's `name`); "Typography": the small label
		// in capitals above a group is an `Eyebrow`.
		expect(
			offenders((source, path) =>
				path.endsWith('/TagChip.svelte') ? null : line(source, /\bchipLook\(/)
			)
		).toEqual([]);
		expect(
			offenders((source, path) =>
				path.endsWith('/Eyebrow.svelte')
					? null
					: line(source, /\btracking-wide\b.*\buppercase\b|\buppercase\b.*\btracking-wide\b/)
			)
		).toEqual([]);
	});

	it('keeps the colours of the tags to the tags', () => {
		// A tag's colour says which tag it is (DESIGN.md, "Chips"): only `chipLook()` and the colour
		// picker name them, and the tile of a field's data type, one fixed colour per data type; a
		// mark of another kind is a `Badge`.
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(
					([path, source]) =>
						!/\/(?:colors\.ts|ColorPicker\.svelte|field-type-look\.ts)$/.test(path) &&
						/\(--tag-/.test(source)
				)
				.map(([path]) => path)
		).toEqual([]);
	});

	it('sizes buttons by their size, never by a height of their own', () => {
		// `Button` takes a finger's 44 pixels on a phone by itself (DESIGN.md, "Buttons", "Touch
		// targets"); `min-h-*` is no height of its own.
		const own = /(?<![\w-])(?:max-sm:|sm:|md:|lg:|max-lg:)?(?:h|size)-\d/;
		expect(
			offenders((source, path) => {
				if (path.includes('/components/ui/') || path.endsWith('/IconButton.svelte')) return null;
				const tagged = ['Button', 'IconButton'].flatMap((name) => tags(source, name));
				return (
					tagged.find((tag) => {
						// `class={action}` or `class={cn(action, …)}`: a constant of the same file.
						const named = /\sclass=\{(?:cn\()?(\w+)/.exec(tag)?.[1];
						const constant =
							named && new RegExp(`(?:const|@const) ${named} =([^;}]*)`).exec(source)?.[1];
						const own_class = /\sclass=(?:"[^"]*"|\{[^}]*\})/.exec(tag)?.[0] ?? '';
						return own.test(own_class) || own.test(constant ?? '');
					}) ?? null
				);
			})
		).toEqual([]);
	});

	it('keeps the reach of an inline button, and keeps it out of running text', () => {
		// DESIGN.md, "Buttons": `inline` carries its 24 px, and 44 px on a phone, itself; a page
		// neither takes it back (`min-h-0`, `min-w-0`, `sm:min-h-0`, `h-*`, `size-*`, also through
		// a class constant) nor sets it by hand (`min-h-11`). A word in running text (`p`) is a
		// `text` button.
		const reach = /(?<![\w-])(?:min-h|min-w|h|size)-(?!auto\b)/;
		const handled = (tag: string, source: string) => {
			const named = /\sclass=\{(?:cn\()?(\w+)/.exec(tag)?.[1];
			const constant = named && new RegExp(`(?:const|@const) ${named} =([^;}]*)`).exec(source)?.[1];
			const own_class = /\sclass=(?:"[^"]*"|\{[^}]*\})/.exec(tag)?.[0] ?? '';
			return reach.test(own_class) || reach.test(constant ?? '');
		};
		const inText = (source: string, at: number) =>
			source.slice(0, at).search(/<p[\s>](?![\s\S]*<p[\s>])/) >
			source.slice(0, at).lastIndexOf('</p>');
		const inline = (tag: string) => /\ssize="inline"/.test(tag);
		expect(handled('<Button size="inline" class="sm:min-h-0 text-meta">', '')).toBe(true);
		expect(handled('<Button size="inline" class={cn(INLINE)}>', "const INLINE = 'min-h-11';")).toBe(
			true
		);
		expect(handled('<Button size="inline" class="block h-auto p-0">', '')).toBe(false);
		expect(inText('<p>a <Button size="inline">b</Button></p>', 5)).toBe(true);
		expect(inText('<p>a</p><div><Button size="inline">b</Button></div>', 15)).toBe(false);
		expect(
			offenders((source, path) => {
				if (path.includes('/components/ui/')) return null;
				for (const match of source.matchAll(/<Button\b/g)) {
					const tag = tags(source.slice(match.index), 'Button')[0];
					if (inline(tag) && (handled(tag, source) || inText(source, match.index))) return tag;
				}
				return null;
			})
		).toEqual([]);
	});

	it('shows only the icon of an sm button on a phone through its size, never by hand', () => {
		// DESIGN.md, "Buttons": an `sm` button whose word is for a screen reader on a phone
		// (`max-sm:sr-only`) is `sm-phone-icon`, which makes it 44 px wide there; an `sm` button
		// with that word, or narrowed by its own class (`max-sm:w-11`, `max-sm:px-0`, also through a
		// class constant), is refused.
		const narrowed = /(?<![\w-])max-sm:(?:w-11|px-0)(?![\w-])/;
		expect(
			offenders((source, path) => {
				if (path.includes('/components/ui/')) return null;
				for (const match of source.matchAll(/<Button\b/g)) {
					const tag = tags(source.slice(match.index), 'Button')[0];
					if (!/\ssize="sm"/.test(tag)) continue;
					const named = /\sclass=\{(?:cn\()?(\w+)/.exec(tag)?.[1];
					const constant =
						named && new RegExp(`(?:const|@const) ${named} =([^;}]*)`).exec(source)?.[1];
					const own_class = /\sclass=(?:"[^"]*"|\{[^}]*\})/.exec(tag)?.[0] ?? '';
					const after = match.index + tag.length;
					const body = tag.endsWith('/>')
						? ''
						: source.slice(after, source.indexOf('</Button>', after));
					if (
						narrowed.test(own_class) ||
						narrowed.test(constant ?? '') ||
						/(?<![\w-])max-sm:sr-only(?![\w-])/.test(body)
					)
						return tag;
				}
				return null;
			})
		).toEqual([]);
	});

	it('shows every size of a button in the style guide and has a caller for it', () => {
		// DESIGN.md, "Living style guide": each size of `Button` stands on `/dev/components` and is
		// used somewhere else; the sizes are read from `buttonVariants`.
		const guide = sources['/src/routes/(app)/dev/components/+page.svelte'];
		const sizeOf = (tag: string) => /\ssize="([\w-]+)"/.exec(tag)?.[1];
		const shown = (name: string) => tags(guide, name).map(sizeOf);
		const others = Object.entries(sources).filter(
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

	it('names every table, for the region it is while it scrolls sideways', () => {
		// "Tables": a table wider than its room scrolls in a region the keyboard reaches, which
		// needs a name (`label` of `Table.Root`).
		expect(
			offenders((source) => tags(source, 'Table.Root').find((tag) => !/\slabel=/.test(tag)) ?? null)
		).toEqual([]);
	});

	it('names its error at every field it marks as invalid', () => {
		// "Fields": the error below a field is tied to it with `aria-describedby` (`describedby`
		// at `DateInput` and `PeriodInput`). Not yet where the error stands at a row of a rule or is
		// the form's own. This list may only shrink.
		const NOT_YET = new Set([
			'/src/lib/components/ColorPicker.svelte',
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
		const untied = (tag: string) =>
			/\s(?:aria-)?invalid=/.test(tag) && !/\s(?:aria-)?describedby=/.test(tag);
		expect(untied('<Input id="a" aria-invalid={error ? true : undefined} />')).toBe(true);
		expect(untied('<DateInput invalid={!!error} describedby={errorId} />')).toBe(false);
		const found = offenders((source, path) =>
			NOT_YET.has(path) || path.includes('/components/ui/') || path.includes('/testing/')
				? null
				: (FIELDS.flatMap((name) => tags(source, name)).find(untied) ?? null)
		);
		expect(found).toEqual([]);
		// And none stands in the list that needs it no longer.
		for (const path of NOT_YET)
			expect(FIELDS.flatMap((name) => tags(sources[path], name)).some(untied), path).toBe(true);
	});

	it('scrolls a row sideways with its fade only through lib/sideways.ts', () => {
		// "Tabs and switches": measured, marked and faded in one place, not once per component.
		const own = /mask-image:linear-gradient|data-more-(?:start|end)=/;
		expect(
			Object.entries({ ...sources, ...scripts })
				.filter(([path, source]) => !path.endsWith('/lib/sideways.ts') && own.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('keeps the marks of a tone in the one map, with the one width of a dot', () => {
		// "Colour roles", lane tones: `tones.ts` alone knows mark, dot and stripe. A file that
		// says how a step looks (`step-look.ts`) names icon and word, no class of a lane.
		expect(scripts['/src/lib/step-look.ts']).not.toMatch(/\b(?:bg|ring|border|text)-lane-/);
		// A dot's ground with its edge is `TONE_DOT`, never written out again.
		const dot = /border-dot border-(lane-\w+|note)-foreground bg-\1\b/;
		expect(dot.test('border-dot border-lane-yellow-foreground bg-lane-yellow')).toBe(true);
		expect(dot.test('border-dot border-dashed border-muted-foreground')).toBe(false);
		expect(
			Object.entries({ ...sources, ...scripts })
				.filter(([path, source]) => path !== '/src/lib/tones.ts' && dot.test(source))
				.map(([path]) => path)
		).toEqual([]);
		// No border around a box in a free width: `border-dot` is the one beyond the scale. (A
		// line drawn with one side of a box, a rail or a legend's sample, is no such border.)
		const free = /(?<![\w-])border-\[[\d.]+px\]/;
		expect(free.test('size-4 rounded-full border-[1.5px] border-muted-foreground')).toBe(true);
		expect(free.test('w-0 border-l-[3px] border-dashed')).toBe(false);
		expect(
			Object.entries({ ...sources, ...scripts })
				.filter(([, source]) => free.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('draws no action on the colour of a lane', () => {
		// "Lane colours mean state, nothing else" (DESIGN.md, "Principles"): what one presses
		// takes a variant of `Button`. A hover on a lane's ground is the mark of such an action.
		const action = /\bhover:bg-lane-/;
		expect(
			Object.entries({ ...sources, ...scripts })
				.filter(([, source]) => action.test(source))
				.map(([path]) => path)
		).toEqual([]);
		expect(action.test('bg-lane-yellow ring-1 hover:bg-lane-yellow/70')).toBe(true);
		expect(action.test('bg-lane-yellow text-lane-yellow-foreground')).toBe(false);
	});

	it('keeps the buttons in an alert in their variant, never in its tone', () => {
		// DESIGN.md, "Alerts": a button in an alert is a Button of its variants.
		const tone =
			/(?<![\w-])(?:hover:)?(?:bg|text)-(?:note|lane|primary|destructive|caution|warning)/;
		expect(
			offenders((source) => {
				for (const [, inside] of source.matchAll(/<Alert\.Root\b([\s\S]*?)<\/Alert\.Root>/g)) {
					const tinted = ['Button', 'IconButton']
						.flatMap((name) => tags(inside, name))
						.find((tag) => tone.test(/\sclass=(?:"[^"]*"|\{[^}]*\})/.exec(tag)?.[0] ?? ''));
					if (tinted) return tinted;
				}
				return null;
			})
		).toEqual([]);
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

	it("shows a run's progress only in the selection bar of a run on many", () => {
		expect(
			offenders((source, path) =>
				PROGRESS.has(path) || path.includes('/components/ui/') ? null : line(source, /<Progress\b/)
			)
		).toEqual([]);
	});

	it('chooses a contact or a document type by searching, never from a plain Select', () => {
		const lists = /lookup\.(?:contacts|documentTypes)\b|\btypes\.map\(/;
		expect(
			offenders((source) => {
				for (const match of source.matchAll(/<Select\b[\s\S]*?\/>/g)) {
					if (lists.test(match[0])) return match[0].split('\n')[0];
				}
				return null;
			})
		).toEqual([]);
	});

	it('builds every rule, of documents and of mails, from one set of parts', () => {
		const own = (name: string) => `/src/lib/components/rules/${name}.svelte`;
		expect(
			offenders((source, path) =>
				path === own('ModeSelect') ? null : line(source, /m\.rule_mode_(?:all|any)\(/)
			)
		).toEqual([]);
		expect(
			offenders((source, path) =>
				path === own('RuleRow') ? null : line(source, /rounded-xl border bg-background p-3/)
			)
		).toEqual([]);
		expect(
			offenders((source, path) =>
				path === own('DryRunGroup') ? null : line(source, /m\.rule_group_(?:fold|unfold)\(/)
			)
		).toEqual([]); // One tree of conditions: the group and its reading are built once, for every kind.
		expect(
			offenders((source, path) =>
				path === own('ConditionGroup') ? null : line(source, /m\.rule_(?:negate|add_group)\(/)
			)
		).toEqual([]);
		expect(
			offenders((source, path) =>
				path.endsWith('/lib/rules/tree.ts')
					? null
					: line(source, /m\.rule_group_(?:not_)?(?:all|any)\(/)
			)
		).toEqual([]);
		// One switch and one way to switch, for rules, mailboxes and webhooks (`lib/rules/switch.ts`).
		expect(
			offenders((source, path) =>
				path === own('RuleSwitch') ? null : line(source, /m\.rule_switch_(?:on|off)\(/)
			)
		).toEqual([]);
		const switched = /m\.(?:rule|mailbox|webhook)_switched_(?:on|off)\(/;
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => !path.endsWith('/lib/rules/switch.ts') && switched.test(source))
				.map(([path]) => path)
		).toEqual([]);
		for (const form of ['RuleBuilder', 'MailRuleForm']) {
			expect(sources[own(form)]).toMatch(/<ConditionGroup\b/);
		}
		for (const view of ['RuleView', 'ChannelRuleView']) {
			expect(sources[own(view)]).toMatch(/<ConditionTree\b/);
		}
	});

	it('spaces every page by gap-6 on every width, the document page by gap-4', () => {
		const frame = /^<div class="flex flex-col (gap-\d+)[^"]*"/m;
		expect(
			offenders((source, path) => {
				if (!path.startsWith('/src/routes/(app)/') || !path.endsWith('/+page.svelte')) return null;
				const gap = frame.exec(source)?.[1];
				if (gap === undefined) return null;
				const wanted = path === '/src/routes/(app)/documents/[id]/+page.svelte' ? 'gap-4' : 'gap-6';
				return gap === wanted ? null : `page frame ${gap}`;
			})
		).toEqual([]);
		expect(offenders((source) => line(source, /\bgap-4 sm:gap-6\b/))).toEqual([]);
	});

	it('formats in the language of the UI through lib/i18n.ts, never by a locale of its own', () => {
		// DESIGN.md, "Formats": dates, numbers and lists follow the UI language.
		const own =
			/resolvedOptions\(\)\.timeZone|documentElement\.lang\b(?!\s*=)|toLocaleDateString\(/;
		const allowed = new Set(['/src/lib/i18n.ts', '/src/lib/dates.ts']);
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => !allowed.has(path) && own.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('takes today from the server’s day, never from the browser’s clock', () => {
		// "Resubmission and retention": due, expired and the first day a resubmission may take
		// count today as the core does, in the time zone of `TZ` (`lib/server-day.svelte.ts`); a
		// day taken from a time by its first ten characters (`isoDayUtc`) is the one in `lib/dates.ts`.
		const own =
			/\bisoDay(?:Local|Utc|In)\(\s*(?:new Date\(\)|Date\.now\(\))|\.toISOString\(\)\.slice\(0,\s*10\)/;
		expect(own.test('const today = isoDayLocal(new Date());')).toBe(true);
		expect(own.test('const today = new Date().toISOString().slice(0, 10);')).toBe(true);
		expect(own.test('const today = new Date(Date.now()).toISOString().slice(0, 10);')).toBe(true);
		expect(own.test('const today = serverDay.today();')).toBe(false);
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(
					([path, source]) =>
						path !== '/src/lib/server-day.svelte.ts' &&
						path !== '/src/lib/dates.ts' &&
						!EXCEPTIONS.browserToday.has(path) &&
						own.test(source)
				)
				.map(([path]) => path)
		).toEqual([]);
		// Where a resubmission or a retention date is shown or chosen, no clock of the browser.
		const states =
			/\/(?:resubmission\.ts|DocumentStateMarks\.svelte|KeepingCard\.svelte|RuleReviews\.svelte|ResubmitDialog\.svelte)$/;
		const named = [...Object.entries(sources), ...Object.entries(scripts)].filter(([path]) =>
			states.test(path)
		);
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
		expect(
			[...Object.entries(sources), ...Object.entries(scripts)]
				.filter(([path, source]) => path !== '/src/lib/theme.ts' && named.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('draws a dot of alert only as AlertDot, with its words', () => {
		expect(
			offenders((source, path) =>
				path.endsWith('/AlertDot.svelte')
					? null
					: line(
							source,
							/size-\[7px\]|size-2 (?:shrink-0 )?rounded-full bg-(?:destructive|lane-yellow)/
						)
			)
		).toEqual([]);
	});

	it("gives the date picker's arrows and days and the rows of choice lists a finger's size", () => {
		const picker = sources['/src/lib/components/DateInput.svelte'];
		expect(picker).toMatch(/<DatePicker\.Day\b[^>]*\bmax-sm:size-11\b/);
		// The arrows are drawn by the field itself, inside the library's part.
		for (const part of ['PrevButton', 'NextButton']) {
			const [, inside = ''] =
				new RegExp(`<DatePicker\\.${part}>([\\s\\S]*?)</DatePicker\\.${part}>`).exec(picker) ?? [];
			expect(inside).toMatch(/<button\b[^>]*\bmax-sm:size-11\b/);
		}
		for (const list of ['MultiPicker', 'FilterValues'])
			expect(sources[`/src/lib/components/${list}.svelte`]).toMatch(
				// 44 px, or the 48 px of a row in a sheet from the bottom.
				/<(?:label|button)\b[^>]*\bmax-sm:min-h-1[12]\b/
			);
	});

	it('gives a section title its help through SectionTitle tip', () => {
		expect(
			offenders((source, path) =>
				path.endsWith('/SectionTitle.svelte')
					? null
					: (/<\/SectionTitle>\s*<InfoTip\b/.exec(source)?.[0] ?? null)
			)
		).toEqual([]);
	});

	it('waits in tests for a signal or on fake time, never a fixed while', () => {
		// `lib/testing/time.ts`. A turn of the event loop (`setTimeout(…, 0)`, or none) is no while.
		/** The second argument of each `setTimeout(` and `setInterval(` call in the source that is
		 * not 0, and each import from `timers/promises`, whose waits are fixed whatever they are
		 * named. */
		const fixedWaits = (source: string): string[] => {
			const found: string[] = [];
			for (const timers of source.matchAll(/\bfrom\s*['"](?:node:)?timers\/promises['"]/g))
				found.push(timers[0]);
			for (const call of source.matchAll(/\b(?:setTimeout|setInterval)\(/g)) {
				let depth = 1;
				let at = call.index + call[0].length;
				let start = at;
				const args: string[] = [];
				for (; at < source.length && depth > 0; at++) {
					const char = source[at];
					if ('([{'.includes(char)) depth++;
					else if (')]}'.includes(char)) depth--;
					else if (char === ',' && depth === 1) {
						args.push(source.slice(start, at));
						start = at + 1;
					}
				}
				args.push(source.slice(start, at - 1));
				const wait = args[1]?.trim();
				if (wait !== undefined && wait !== '' && wait !== '0') found.push(wait);
			}
			return found;
		};
		expect(fixedWaits('await new Promise((resolve) => setTimeout(resolve, 20));')).toEqual(['20']);
		expect(fixedWaits('setTimeout(resolve, DOUBLE_MS + 100)')).toEqual(['DOUBLE_MS + 100']);
		expect(fixedWaits('setTimeout(() => resolve(), 50)')).toEqual(['50']);
		expect(fixedWaits('setTimeout(() => {\n\tdone();\n}, wait(1, 2))')).toEqual(['wait(1, 2)']);
		expect(fixedWaits('await new Promise((resolve) => setInterval(resolve, 50));')).toEqual(['50']);
		expect(fixedWaits("import { setTimeout as pause } from 'node:timers/promises';")).toEqual([
			"from 'node:timers/promises'"
		]);
		expect(fixedWaits('import { setTimeout } from "timers/promises";')).toEqual([
			'from "timers/promises"'
		]);
		expect(fixedWaits('setInterval(resolve, 0)')).toEqual([]);
		expect(fixedWaits('setInterval(poll)')).toEqual([]);
		expect(fixedWaits("import { promisify } from 'node:util';")).toEqual([]);
		expect(fixedWaits('setTimeout(resolve, 0)')).toEqual([]);
		expect(fixedWaits('setTimeout(resolve)')).toEqual([]);
		expect(fixedWaits('setTimeout(() => {\n\tdone();\n})')).toEqual([]);
		expect(fixedWaits('setTimeout(() => later(1, 2), 0)')).toEqual([]);
		const tests = import.meta.glob<string>('/src/**/*.test.ts', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		expect(Object.keys(tests).length).toBeGreaterThan(200);
		expect(
			Object.entries(tests)
				.filter(([, source]) => fixedWaits(source).length > 0)
				.map(([path]) => path)
		).toEqual([]);
	});

	it('writes a number a test looks for through formatNumber, never with its separator typed', () => {
		// A negative expectation on `'1.724'` (a German number in an English run) can never fail.
		const TYPED = /\b\w+: ['"]\d+(?:\.\d{3})+['"]/;
		/** The first argument of a call `m.<name>(…)` in the source that types a number under any
		 * key. */
		const typed = (source: string): string | null => {
			for (const call of source.matchAll(/\bm\.\w+\(/g)) {
				let depth = 1;
				let at = call.index + call[0].length;
				const start = at;
				for (; at < source.length && depth > 0; at++) {
					if ('([{'.includes(source[at])) depth++;
					else if (')]}'.includes(source[at])) depth--;
				}
				const found = TYPED.exec(source.slice(start, at));
				if (found) return found[0];
			}
			return null;
		};
		expect(typed("m.search_total({ count: '1.724' })")).toBe("count: '1.724'");
		expect(typed('m.search_total({ count: "3.500" })')).toBe('count: "3.500"');
		expect(typed("m.mailbox_log_info({ kept: '1.500', seen: 2 })")).toBe("kept: '1.500'");
		expect(typed("m.mailbox_log_info({\n\tseen: 2,\n\tkept: '12.345.678'\n})")).toBe(
			"kept: '12.345.678'"
		);
		expect(typed('m.search_total({ count: formatNumber(1724) })')).toBeNull();
		expect(typed("m.version({ count: '1.5' })")).toBeNull();
		expect(typed("m.mailbox_log_info({ kept: '1.5' })")).toBeNull();
		// A number outside a message is a value.
		expect(typed("const row = { kept: '1.500' };")).toBeNull();
		expect(typed("m.search_total({ count: 1 });\nconst row = { kept: '1.500' };")).toBeNull();
		const tests = import.meta.glob<string>('/src/**/*.test.ts', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		expect(Object.keys(tests).length).toBeGreaterThan(200);
		expect(
			Object.entries(tests)
				.filter(([, source]) => typed(source) !== null)
				.map(([path]) => path)
		).toEqual([]);
	});

	it('answers a fake API in tests through lib/testing/api.ts, never by a json of its own', () => {
		const tests = import.meta.glob<string>('/src/**/*.test.ts', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		expect(
			Object.entries(tests)
				.filter(
					([, source]) =>
						/\bfunction json\(/.test(source) ||
						/Response\.json\(|new Response\(\s*JSON\.stringify\(/.test(source)
				)
				.map(([path]) => path)
		).toEqual([]);
	});

	it('builds a problem in tests as the API does, through lib/testing/api.ts', () => {
		const tests = import.meta.glob<string>('/src/**/*.test.ts', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		// The fakes of a stale CSRF token; the builder's own test.
		const byHand = new Set([
			'/src/lib/session.test.ts',
			'/src/lib/api/fetch.test.ts',
			'/src/lib/testing/api.test.ts'
		]);
		const PROBLEM =
			/type: 'about:blank'|\btitle: '[^']*',\s*status: [45]\d\d|\bdetail: [^,}]+,\s*status: [45]\d\d|json\(\{\s*detail: [^}]*\},\s*[45]\d\d\)/;
		expect(PROBLEM.test("json({\n\ttitle: 'Conflict',\n\tstatus: 409\n}, 409)")).toBe(true);
		expect(PROBLEM.test("json({ detail: 'down' }, 500)")).toBe(true);
		expect(PROBLEM.test("problem(409, { detail: 'taken' })")).toBe(false);
		expect(
			Object.entries(tests)
				.filter(([path, source]) => !byHand.has(path) && PROBLEM.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('answers in a fake API only what a test routes, never everything', () => {
		const tests = import.meta.glob<string>('/src/**/*.test.ts', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		// The client's own tests: one call each, its answer in order.
		const inOrder = new Set(['/src/lib/api/fetch.test.ts', '/src/lib/session.test.ts']);
		const EVERYTHING =
			/\bfetchMock\.mock(?:Implementation|ResolvedValue)\(|vi\.fn\(async \(\) =>\s*json\(/;
		expect(EVERYTHING.test('fetchMock.mockImplementation(async () => json({}));')).toBe(true);
		expect(EVERYTHING.test('vi.fn(async () =>\n\tjson({}))')).toBe(true);
		expect(EVERYTHING.test('fetchMock.mockResolvedValueOnce(json({}));')).toBe(false);
		expect(
			Object.entries(tests)
				.filter(([path, source]) => !inOrder.has(path) && EVERYTHING.test(source))
				.map(([path]) => path)
		).toEqual([]);
	});

	it('takes what every test needs from lib/testing and the setup, never from a copy', () => {
		// What stands once in `lib/testing` and the setup (`web/README.md`, "Layout"), by the trace a
		// copy of it leaves.
		const tests = import.meta.glob<string>('/src/**/*.test.ts', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		const COPIES: Record<string, RegExp> = {
			'signIn (lib/testing/session.ts)': /session\.start\(\{\s*user:/,
			'navigation.ts (lib/testing)':
				/vi\.mock\('\$app\/navigation', \(\) => \(\{\s*(?:(?:goto|beforeNavigate|afterNavigate): vi\.fn\(\),?\s*)+\}\)\)/,
			'app-state.ts, app-navigation.ts (lib/testing)':
				/import\('#lib\/testing\/page-state\.svelte\.ts'\)\)\.(?:testPage|fakeGoto)/,
			'unstubGlobals (vite.config.ts)':
				/(?:after|before)Each\((?:async )?\(\) => (?:\{[^}]*)?vi\.unstubAllGlobals\(\)/,
			'the pointer (tests/setup.ts)': /pointerEventsCheck|body\.style\.pointerEvents = /,
			// The master data, the log and the browser.
			'lookupOf (lib/testing/master-data.ts)': /as unknown as Lookup\b/,
			'logEntry (lib/testing/pipeline.ts)': /\bpipeline_version: 'test'/,
			'withoutStorage (lib/testing/browser.ts)': /throw new Error\('blocked'\)/,
			'deviceOf (lib/testing/browser.ts)': /defineProperty\(navigator, 'maxTouchPoints'/,
			// A mailbox, a webhook, a lens, the jobs, the event stream, the page, a user.
			'mailboxOf (lib/testing/system.ts)': /\bstep_failed_at: null,\s*step_failed: null,/,
			'webhookOf (lib/testing/system.ts)': /\bmax_open_tasks: \d+,\s*model_call:/,
			'jobsSummaryOf (lib/testing/system.ts)': /\bkinds: \[\s*\{ kind: '[a-z_.]+', running:/,
			'lensOf (lib/testing/documents.ts)': /\bsort_field_id: null,\s*grouping:/,
			'FakeEventSource, streamEvents (lib/testing/events.ts)': /\bevents\.useFactory\(\s*\(\)/,
			'testPage (lib/testing/app-state.ts)':
				/vi\.mock\('\$app\/state', \(\) => \(\{\s*page: \{[^}]*\burl\b/,
			'signIn (lib/testing/session.ts) for a user': /\bsession\.user = \{/,
			// The tooltip that shows, and the wait for it.
			'shownTooltip, tooltipOf (lib/testing/tooltip.ts)':
				/querySelector\(\s*'\[data-slot="tooltip-content"\]:not\(\[data-state="closed"\]\)'/
		};
		expect(
			Object.entries(tests).flatMap(([path, source]) =>
				Object.entries(COPIES)
					.filter(([, copy]) => copy.test(source))
					.map(([shared]) => `${path}: ${shared}`)
			)
		).toEqual([]);
	});

	it('writes the API prefix once, beside the typed calls that need it as their type', () => {
		// `BASE_API` in `lib/api/base.ts`; `api.GET('/api/v1/…')` keeps the literal.
		const found = [...Object.entries(sources), ...Object.entries(scripts)].flatMap(
			([path, source]) => {
				if (path === '/src/lib/api/base.ts' || path === '/src/lib/api/schema.ts') return [];
				const bare = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/<!--[\s\S]*?-->/g, '');
				return [...bare.matchAll(/['"`]\/api\/v1/g)]
					.filter((hit) => !/\.(?:GET|POST|PUT|PATCH|DELETE)\(\s*$/.test(bare.slice(0, hit.index)))
					.map(() => path);
			}
		);
		expect(found).toEqual([]);
	});

	it('links inside DESIGN.md only to headings it has', async () => {
		const design = (await import('../DESIGN.md?raw')).default;
		const slug = (heading: string) =>
			heading
				.toLowerCase()
				.replace(/[`*_]/g, '')
				.replace(/[^\p{L}\p{N} -]/gu, '')
				.replace(/ /g, '-');
		const anchors = new Set(
			[...design.matchAll(/^#{2,4} (.+)$/gm)].map((match) => slug(match[1].trim()))
		);
		const links = [...design.matchAll(/\]\(#([^)]+)\)/g)].map((match) => match[1]);
		expect(links.filter((link) => !anchors.has(link))).toEqual([]);
	});

	it('pads a card by its size, never a flush card by hand', () => {
		// DESIGN.md, "Spacing and layout": `Card` sizes only; `flush` is for a card whose rows pad.
		const padding = /(?<![\w-])(?:sm:|max-sm:)?p[xytrbl]?-\d/;
		expect(
			offenders((source, path) => {
				if (path.includes('/components/ui/') || EXCEPTIONS.flushPadding.has(path)) return null;
				const card = tags(source, 'Card.Root').find(
					(tag) =>
						/\ssize="flush"/.test(tag) &&
						padding.test(/\sclass=(?:"[^"]*"|\{[^}]*\})/.exec(tag)?.[0] ?? '')
				);
				if (card) return card;
				return (
					[...source.matchAll(/cardVariants\(\{\s*size:\s*'flush'\s*\}\),([^)]*)/g)].find((hit) =>
						padding.test(hit[1])
					)?.[0] ?? null
				);
			})
		).toEqual([]);
	});

	it('shows the owl only where a moment is rare: sign-in, not found, nothing waiting, no document', () => {
		expect(
			offenders((source, path) => (MASCOT.has(path) ? null : line(source, /<Mascot\b/)))
		).toEqual([]);
		expect(
			offenders((source, path) =>
				MASCOT_NOTES.has(path)
					? null
					: (tags(source, 'EmptyNote').find((tag) => /\bmascot\b/.test(tag)) ?? null)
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
			offenders((source, path) =>
				own.has(path) || !/icons\/chevron-right['"]/.test(source)
					? null
					: line(source, /icons\/chevron-left['"]/)
			)
		).toEqual([]);
	});

	it('takes the ground, the edge and the ring of a lane from tones.ts, never written by hand', () => {
		const LANE = /(?<![\w-])(?:bg|border|ring)-lane-\w+/;
		const written = [...Object.entries(sources), ...Object.entries(scripts)]
			.filter(([path, source]) => path !== '/src/lib/tones.ts' && LANE.test(source))
			.map(([path, source]) => `${path}: ${LANE.exec(source)?.[0]}`);
		expect(written).toEqual([]);
	});

	it('carries no ID of a review finding in a test name, a comment or the code', () => {
		// An ID such as two capitals, an optional digit, a hyphen, an optional K and two digits points
		// to the why and when of an earlier review; those live in the vault only, not in this
		// repository. The same with one capital is an ID in a comment or the name of a test only:
		// in data, such as the number of a document, it is a value.
		const ID = /\b[A-Z]{2}\d?-K?\d{2}\b/;
		const SHORT = /\b[A-Z]-K?\d{2}\b/;
		const COMMENT = /\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|(?<![:\w'"`\\/])\/\/[^\n]*/g;
		const quoted = (group: number) => `(['"\`])((?:\\\\.|(?!\\${group})[^\\n])*)\\${group}`;
		const NAME = new RegExp(
			`\\b(?:it|test|describe)(?:\\.\\w+)*\\(\\s*${quoted(1)}|\\.each\\b[\\s\\S]*?\\)\\(\\s*${quoted(3)}`,
			'g'
		);
		/** The first line of the source that carries an ID: of two capitals anywhere, of one
		 * capital in a comment or in the name of a test. */
		const carried = (source: string): string | null => {
			const named = [...source.matchAll(NAME)].map((match) => match[2] ?? match[4] ?? '');
			const short = [...source.matchAll(COMMENT)].map((match) => match[0]).concat(named);
			return (
				line(source, ID) ??
				short
					.find((text) => SHORT.test(text))
					?.split('\n')
					.find((text) => SHORT.test(text)) ??
				null
			);
		};
		// Each in two parts, so that this file, which the guard reads too, carries none.
		for (const [letters, number] of [
			['AB', '12'],
			['AB', 'K12'],
			['AB1', '05'],
			['AB3', 'K07']
		])
			expect(carried(`// ${letters}-${number}`), `${letters} ${number}`).not.toBeNull();
		for (const other of ['UTF-8', 'ISO-27001', 'A4-12', 'AB123-45', 'ab1-05', 'SHA-256'])
			expect(carried(`// ${other}`), other).toBeNull();
		for (const [letter, number] of [
			['G', '03'],
			['S', '15'],
			['C', 'K07']
		]) {
			const id = `${letter}-${number}`;
			for (const source of [
				`// as ${id} asked`,
				`const a = 1; // as ${id} asked`,
				`/* as ${id} asked */`,
				`/**\n * As ${id} asked.\n */`,
				`<!-- as ${id} asked -->`,
				`it('as ${id} asked', () => {});`,
				`it.skip("as ${id} asked", () => {});`,
				`describe(\`as ${id} asked\`, () => {});`,
				`it.each([1, 2])('as ${id} asked: %s', () => {});`,
				`test.each([\n\t[1],\n\t[2]\n])('as ${id} asked', () => {});`
			])
				expect(carried(source), source).not.toBeNull();
			// An ID of one capital in data is a value.
			for (const source of [
				`const number = '${id}';`,
				`expect(row.number).toBe("${id}");`,
				`const row = { number: '${id}' };`,
				`it('keeps a number', () => {\n\texpect(label).toBe('${id}');\n});`,
				`const url = 'https://example.org/${id}'; // the document`,
				`fetch('http://example.org/${id}');`
			])
				expect(carried(source), source).toBeNull();
		}
		const files = {
			...import.meta.glob<string>(['/src/**/*.{ts,svelte,js}', '!/src/lib/paraglide/**'], {
				query: '?raw',
				import: 'default',
				eager: true
			}),
			...import.meta.glob<string>('/tests/**/*.{ts,mts,js,svelte}', {
				query: '?raw',
				import: 'default',
				eager: true
			}),
			// A glob leaves out the file it stands in.
			'/tests/design-system.test.ts': thisFile
		};
		const found: string[] = [];
		// What is read: a floor under it, so that a pattern that finds nothing fails.
		expect(Object.keys(files).length).toBeGreaterThan(500);
		expect(Object.keys(files).some((path) => path.startsWith('/tests/e2e/'))).toBe(true);
		for (const [path, source] of Object.entries(files)) {
			const hit = carried(source);
			if (hit !== null) found.push(`${path}: ${hit.trim().slice(0, 120)}`);
		}
		expect(found, 'The why and when of a change belong in the vault, not in a name.').toEqual([]);
	});
});
