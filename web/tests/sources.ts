// The sources of the web UI as the tests over files read them (`design-system.test.ts`,
// `no-raw-*.test.ts` and the others): which files count, and how a rule looks into one.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { parse, type AST } from 'svelte/compiler';

/** Sources by path. */
export type Sources = Record<string, string>;

/** The components and pages, without the stand-ins of the tests (`lib/testing`). */
export const components: Sources = import.meta.glob<string>(
	['/src/**/*.svelte', '!/src/lib/testing/**'],
	{ query: '?raw', import: 'default', eager: true }
);

/** The modules: no test, no helper of the tests, nothing generated (`lib/paraglide`, the types
 * of the API). */
export const modules: Sources = import.meta.glob<string>(
	[
		'/src/**/*.ts',
		'!/src/**/*.test.ts',
		'!/src/lib/testing/**',
		'!/src/lib/paraglide/**',
		'!/src/lib/api/schema.ts'
	],
	{ query: '?raw', import: 'default', eager: true }
);

/** What the web UI is made of, by hand. */
export const product: Sources = { ...components, ...modules };

/** The tests beside the modules and components. */
export const tests: Sources = import.meta.glob<string>('/src/**/*.test.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});

/** The helpers of the tests (`lib/testing`). */
export const testing: Sources = import.meta.glob<string>(
	['/src/lib/testing/*.ts', '!/src/**/*.test.ts'],
	{ query: '?raw', import: 'default', eager: true }
);

/** The tests over many files and what they stand on (`tests/`), without the Playwright specs. */
export const overFiles: Sources = import.meta.glob<string>('/tests/*.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});

/** A rule over a file: what in its source breaks it first, or null. */
export type Rule = (source: string, path: string) => string | null;

/** The files that break a rule: each with the first offending line. Those of `except` may break
 * it; one of them that does no longer is told too, so that a list of exceptions only shrinks. */
export function offenders(
	rule: Rule,
	{ files = product, except = [] }: { files?: Sources; except?: Iterable<string> } = {}
): string[] {
	const found: string[] = [];
	const unused = new Set(except);
	const allowed = new Set(unused);
	for (const [path, source] of Object.entries(files)) {
		const hit = rule(source, path);
		if (hit === null) continue;
		if (allowed.has(path)) unused.delete(path);
		else found.push(`${path}: ${hit.trim().slice(0, 120)}`);
	}
	return [...found, ...[...unused].map((path) => `${path}: an exception it needs no longer`)];
}

/** The first line of `source` that matches `pattern`, or null. */
export function line(source: string, pattern: RegExp): string | null {
	return source.split('\n').find((text) => pattern.test(text)) ?? null;
}

/** The opening tags of `name` (`<Button ...>`, across lines). */
export function tags(source: string, name: string): string[] {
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

/** The anchor of a heading of a Markdown file, as GitHub builds it. */
export function slug(heading: string): string {
	return heading
		.trim()
		.toLowerCase()
		.replace(/[^\p{L}\p{N}\s_-]/gu, '')
		.replace(/ /g, '-');
}

/** A node of the tree the Svelte parser builds, of the markup or of a script. */
export interface Node {
	type?: string;
	name?: string;
	[key: string]: unknown;
}

/** What `read` finds in a source, read once. */
function once<T>(read: (source: string) => T): (source: string) => T {
	const known = new Map<string, T>();
	return (source) => {
		if (!known.has(source)) known.set(source, read(source));
		return known.get(source)!;
	};
}

/** The tree of a component's source, parsed once. */
export const treeOf = once<AST.Root>((source) => parse(source, { modern: true }));

/** The source of a module as the script of a component, which `treeOf` can parse. */
export function asComponent(source: string): string {
	return `<script lang="ts">\n${source}\n</script>`;
}

/** The nodes of a tree of the Svelte parser that `pick` takes, without what lies in a node of
 * one of the types `skip`. */
export function nodesOf(tree: unknown, pick: (node: Node) => boolean, skip: string[] = []): Node[] {
	const found: Node[] = [];
	const visit = (value: unknown): void => {
		if (Array.isArray(value)) {
			value.forEach(visit);
			return;
		}
		if (!value || typeof value !== 'object') return;
		const node = value as Node;
		if (pick(node)) found.push(node);
		if (skip.includes(node.type ?? '')) return;
		for (const [key, child] of Object.entries(node)) {
			if (key !== 'parent') visit(child);
		}
	};
	visit(tree);
	return found;
}

/** The elements and components of a component's markup that are called one of `names`, or all. */
export function elementsOf(source: string, ...names: string[]): Node[] {
	return nodesOf(
		treeOf(source).fragment,
		({ attributes, name }) =>
			Array.isArray(attributes) && (names.length === 0 || names.includes(name ?? ''))
	);
}

/** The attributes written on a node of the markup, by name; spread ones are left out. */
export function attributesOf(node: Node): Node[] {
	const attributes = Array.isArray(node.attributes) ? (node.attributes as Node[]) : [];
	return attributes.filter((attribute) => attribute.type === 'Attribute');
}

/** Whether `expression` is an object written out with the key `name` (`{ title: text }`), also
 * the one a rune holds (`$derived({ title })`). */
export function objectWith(expression: Node | undefined, name: string): boolean {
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
export function carries(node: Node, name: string, objects = new Set<string>()): boolean {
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

/** The opening tag of a node of the markup, as its source writes it. */
export function tagOf(node: Node, source: string): string {
	return tags(source.slice(node.start as number), node.name!)[0];
}

/** A class of Tailwind taken apart. */
export interface Utility {
	/** As the source writes it: `max-sm:hover:-mt-2!`. */
	written: string;
	/** What it stands behind, the outermost first: `max-sm`, `hover`. */
	variants: string[];
	/** What it sets, without the mark of an important one: `-mt-2`. */
	core: string;
}

/** A class taken apart at its colons; one within brackets belongs to what they hold
 * (`data-[size=sm]:h-6`, `[font-size:13px]`, `text-(length:--size)`). */
export function utility(written: string): Utility {
	const variants: string[] = [];
	let depth = 0;
	let from = 0;
	for (let at = 0; at < written.length; at++) {
		if ('[('.includes(written[at])) depth++;
		else if ('])'.includes(written[at])) depth--;
		else if (written[at] === ':' && depth === 0) {
			variants.push(written.slice(from, at));
			from = at + 1;
		}
	}
	return { written, variants, core: written.slice(from).replace(/^!|!$/, '') };
}

/** The classes in each text of a tree that may hold some: a string, a template string without its
 * expressions, the text of an attribute, the name of a `class:` directive. Comments and what
 * stands between the tags hold none. */
function classTexts(tree: unknown): Utility[][] {
	const texts = nodesOf(tree, () => true).map((node): string => {
		if (node.type === 'Literal' && typeof node.value === 'string') return node.value;
		if (node.type === 'TemplateLiteral')
			return (node.quasis as { value: { cooked: string } }[])
				.map(({ value }) => value.cooked)
				.join(' ');
		if (node.type === 'Attribute')
			return ([node.value].flat() as Node[])
				.map((part) => (part.type === 'Text' ? String(part.data) : ''))
				.join(' ');
		return node.type === 'ClassDirective' ? node.name! : '';
	});
	return texts
		.map((text) => text.split(/\s+/).filter(Boolean).map(utility))
		.filter(({ length }) => length);
}

/** The classes in what a component's script and markup give each name: a variable, a function. */
const named = once((source) => {
	const found = new Map<string, Utility[]>();
	const pick = ({ type }: Node) => type === 'VariableDeclarator' || type === 'FunctionDeclaration';
	for (const { id, init, body } of nodesOf(treeOf(source), pick)) {
		const name = (id as Node).name ?? '';
		found.set(name, [...(found.get(name) ?? []), ...classTexts(init ?? body).flat()]);
	}
	return found;
});

/** The classes an element or a component of the markup carries: those its `class` writes, those of
 * what it names there (`class={cn(look, …)}`), and its `class:` directives. */
export function classesOf(node: Node, source: string): Utility[] {
	const attributes = node.attributes as Node[];
	const own = attributes.filter(({ type, name }) => type === 'Attribute' && name === 'class');
	const names = nodesOf(own, ({ type }) => type === 'Identifier').map(({ name }) => name!);
	return [
		...classTexts(own).flat(),
		...names.flatMap((name) => named(source).get(name) ?? []),
		...classTexts(attributes.filter(({ type }) => type === 'ClassDirective')).flat()
	];
}

/** Whether one of the classes sets what `core` says, behind whatever variants. */
export function sets(classes: Utility[], core: string | RegExp): boolean {
	return classes.some((own) =>
		typeof core === 'string' ? own.core === core : core.test(own.core)
	);
}

const inModule = once((source) => classTexts(treeOf(asComponent(source))));
const inComponent = once((source) => [
	...classTexts(treeOf(source)),
	...elementsOf(source).map((node) => classesOf(node, source))
]);

/** The rule against each class of a file that `wrong` takes: by what it sets, or together with the
 * classes beside it, in its text or on its element. */
export function classRule(wrong: RegExp | ((own: Utility, beside: Utility[]) => boolean)): Rule {
	const takes = wrong instanceof RegExp ? ({ core }: Utility) => wrong.test(core) : wrong;
	return (source, path) => {
		for (const classes of path.endsWith('.ts') ? inModule(source) : inComponent(source)) {
			const hit = classes.find((own) => takes(own, classes));
			if (hit) return `${hit.written} in "${classes.map(({ written }) => written).join(' ')}"`;
		}
		return null;
	};
}

/** The rule against each element or component of the markup whose classes, all together, `wrong`
 * takes: of those called one of `names`, or of all. */
export function elementRule(names: string[], wrong: (classes: Utility[]) => boolean): Rule {
	return (source, path) => {
		if (path.endsWith('.ts')) return null;
		const hit = elementsOf(source, ...names).find((node) => wrong(classesOf(node, source)));
		return hit ? tagOf(hit, source) : null;
	};
}
