// A test answers the API through `fakeApi` (`lib/testing/api.ts`), which fails the test when a
// request has no route: no test sets `fetch` to a fake of its own that answers whatever is asked.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';

/** The tests that set `fetch` to a fake of their own, each with why it has to. This list may
 * only shrink: a test that can route its requests moves onto `fakeApi`. */
const OWN = new Map([
	['/src/lib/api/fetch.test.ts', 'checks the client’s own fetch: headers, answers, failures'],
	[
		'/src/lib/session.test.ts',
		'answers the session’s requests in order, with the hooks of the client'
	],
	['/src/routes/login/login.test.ts', 'answers the sign-in in order and reads what was sent'],
	[
		'/src/lib/components/PdfViewer.test.ts',
		'downloads that stay open, fail or answer with bytes, not with JSON'
	],
	[
		'/src/lib/components/UploadSummary.test.ts',
		'answers the uploads in order, whatever the path, and holds them open'
	],
	['/src/lib/upload.test.ts', 'holds the uploads open and answers them one by one'],
	['/src/lib/push-device.test.ts', 'a network that fails: `fetch` throws'],
	[
		'/src/lib/components/document/DocumentForm.test.ts',
		'chooses between two fakes of `fakeApi`, each of which fails a request it has no route for'
	]
]);

const tests = import.meta.glob<string>('/src/**/*.test.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});

const NAME = '[A-Za-z_$][\\w$]*';

/** The lines of what `name` is declared as in the source, a function or an arrow function: from
 * its first line to the line that closes it, by the indentation the formatter gives. */
function declared(source: string, name: string): string | null {
	const lines = source.split('\n');
	const head = new RegExp(
		`^\\s*(?:export\\s+)?(?:async\\s+)?(?:function\\s+${name}\\b|(?:const|let)\\s+${name}\\s*=\\s*(?:async\\s*)?\\()`
	);
	const first = lines.findIndex((text) => head.test(text));
	if (first === -1) return null;
	const indent = /^\s*/.exec(lines[first])![0];
	let last = first + 1;
	while (
		last < lines.length &&
		(lines[last].trim() === '' || lines[last].startsWith(`${indent}\t`))
	)
		last++;
	return lines.slice(first, last + 1).join('\n');
}

/** The sources of `lib/testing`, by path: what a name imported from there builds is read in them. */
const testing = import.meta.glob<string>('/src/lib/testing/*.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});

/** Where `name` comes from in the source: the file of `lib/testing` it is imported from and the
 * name it has there, or null. In a file of `lib/testing`, `./` stands for that directory. */
function importedFrom(
	source: string,
	name: string,
	inTesting: boolean
): { file: string; exported: string } | null {
	const where = inTesting ? "#lib\\/testing\\/[^']+|\\.\\/[^']+" : "#lib\\/testing\\/[^']+";
	for (const found of source.matchAll(
		new RegExp(`import\\s*\\{([^}]*)\\}\\s*from\\s*'(${where})'`, 'g')
	)) {
		for (const item of found[1].split(',')) {
			const [exported, local = exported] = item.trim().split(/\s+as\s+/);
			if (local === name)
				return { file: `/src/lib/testing/${found[2].replace(/^.*\//, '')}`, exported };
		}
	}
	return null;
}

/** A line that opens the body of a function of its own: an arrow function, a `function`, or a
 * method of an object. What returns in there is not what the function around it gives back. */
const OPENS_FUNCTION =
	/=>\s*\{$|\bfunction\b[^{]*\{$|^\s*(?:async\s+)?(?!(?:if|for|while|switch|catch)\b)(?:[\w$]+|'[^']*'|"[^"]*")\(.*\)\s*(?::[^{]+)?\{$/;

/** What the function `name` of the source gives back, as the text of each returned expression:
 * every `return` of its own, in a branch or a loop too, or the expression of an arrow function
 * without a body. A `return` in a function inside it is that function's. */
function returned(source: string, name: string): string[] | null {
	const body = declared(source, name);
	if (body === null) return null;
	const lines = body.split('\n');
	const indent = /^\s*/.exec(lines[0])![0];
	const arrow = /=>\s*([\s\S]*)$/.exec(body);
	if (!/function\s/.test(lines[0]) && arrow && !arrow[1].startsWith('{'))
		return [arrow[1].replace(/;\s*$/, '')];
	/** How deep the line stands below the first one, by the tabs the formatter gives. */
	const level = (text: string) => /^\t*/.exec(text.slice(indent.length))![0].length;
	/** Whether the line stands in a function inside the one read: by the lines that open the
	 * blocks around it. */
	const inner = (at: number) => {
		let depth = level(lines[at]);
		for (let above = at - 1; above > 0 && depth > 1; above--) {
			if (lines[above].trim() === '' || level(lines[above]) >= depth) continue;
			if (OPENS_FUNCTION.test(lines[above])) return true;
			depth = level(lines[above]);
		}
		return false;
	};
	const results: string[] = [];
	for (let at = 1; at < lines.length; at++) {
		const found = /(?:^|[\s;)])return\b/.exec(lines[at].replace(/(^|\s)\/\/.*$/, ''));
		if (!found || inner(at)) continue;
		let text = lines[at].slice(found.index + found[0].length);
		let depth = 0;
		for (;;) {
			depth += (text.match(/[([{]/g) ?? []).length - (text.match(/[)\]}]/g) ?? []).length;
			if (depth <= 0 || at + 1 >= lines.length) break;
			text += `\n${lines[++at]}`;
		}
		results.push(text.trim().replace(/;$/, ''));
	}
	return results;
}

/** Every value the source gives the name, where it is declared and after. */
function assigned(source: string, name: string): string[] {
	return [
		...source.matchAll(
			new RegExp(`\\b${name}\\s*(?::[^=\\n]+)?=(?![=>])\\s*(?:await\\s+)?([^\\n]*)`, 'g')
		)
	].map((given) => given[1]);
}

/** Whether a call of `name` gives a fake of `fakeApi`: `fakeApi` itself, a function of the source
 * that returns a call that does (every `return`), or a name imported from `lib/testing` whose
 * export there does. `library` holds the sources of `lib/testing`, by path. */
function builds(
	source: string,
	name: string,
	library: Record<string, string> = testing,
	seen: string[] = [],
	file: string | null = null
): boolean {
	if (name === 'fakeApi') return true;
	const key = `${file}:${name}`;
	if (seen.includes(key)) return false;
	const imported = importedFrom(source, name, file !== null);
	if (imported) {
		const there = library[imported.file];
		return (
			there !== undefined &&
			builds(there, imported.exported, library, [...seen, key], imported.file)
		);
	}
	const results = returned(source, name);
	if (results === null || results.length === 0) return false;
	const built = (value: string) => {
		const call = new RegExp(`^(?:await\\s+)?(${NAME})\\(`).exec(value);
		return call !== null && builds(source, call[1], library, [...seen, key], file);
	};
	// A returned name counts by every value the function gives it.
	return results.every((result) => {
		if (!new RegExp(`^${NAME}$`).test(result)) return built(result);
		const values = assigned(declared(source, name)!, result);
		return values.length > 0 && values.every(built);
	});
}

/** What the source sets `fetch` to that is not shown to be a fake of `fakeApi`: anything but a
 * call that builds one, or a name that is only ever set to such a call. */
function ownFakes(source: string, library: Record<string, string> = testing): string[] {
	const found: string[] = [];
	for (const site of source.matchAll(/\bstubGlobal\(\s*'fetch',\s*([\s\S]{0,80})/g)) {
		const argument = site[1];
		const shown = argument.split('\n')[0].trim();
		const call = new RegExp(`^(${NAME})\\(`).exec(argument);
		if (call) {
			if (!builds(source, call[1], library)) found.push(shown);
			continue;
		}
		const name = new RegExp(`^(${NAME})\\s*\\)`).exec(argument);
		if (!name) {
			found.push(shown);
			continue;
		}
		const values = assigned(source, name[1]);
		const fake = (value: string) => {
			const made = new RegExp(`^(${NAME})\\(`).exec(value);
			return made !== null && builds(source, made[1], library);
		};
		if (values.length === 0 || !values.every(fake)) found.push(shown);
	}
	for (const site of source.matchAll(
		/\b(?:globalThis|window|global)\.fetch\s*=|\bspyOn\(\s*(?:globalThis|window|global),\s*'fetch'/g
	))
		found.push(site[0]);
	return found;
}

describe('a fake of the API in a test', () => {
	it.each([
		"vi.stubGlobal('fetch', vi.fn(async (request: Request) => json({})));",
		"vi.stubGlobal(\n\t'fetch',\n\tvi.fn(async () => answers.shift()!)\n);",
		"vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({})));",
		"vi.stubGlobal('fetch', (request: Request) => answer(request));",
		"vi.stubGlobal('fetch', async () => json({}));",
		"vi.stubGlobal('fetch', Object.assign(async () => json({}), {}));",
		"const fetchMock = vi.fn();\nvi.stubGlobal('fetch', fetchMock);",
		"const answer = async () => json({});\nvi.stubGlobal('fetch', answer);",
		"function answer() {\n\treturn json({});\n}\nvi.stubGlobal('fetch', answer);",
		"const api = held();\nvi.stubGlobal('fetch', api.fetchMock);",
		// A name that is a fake of `fakeApi` first and one of its own later.
		"let api = fakeApi();\napi = vi.fn();\nvi.stubGlobal('fetch', api);",
		// A function of the test that builds a fake of its own.
		"function held() {\n\treturn vi.fn(async () => json({}));\n}\nvi.stubGlobal('fetch', held());",
		"import { held } from './helpers.ts';\nvi.stubGlobal('fetch', held());",
		// A name imported from `lib/testing` that is not a fake of `fakeApi`.
		"import { fakeApi, json } from '#lib/testing/api.ts';\nfunction held() {\n\treturn vi.fn(async () => json({}));\n}\nvi.stubGlobal('fetch', held());",
		"import { json } from '#lib/testing/api.ts';\nvi.stubGlobal('fetch', json({}));",
		// A function of the test that calls `fakeApi` and returns something else.
		"function held() {\n\tconst api = fakeApi({});\n\treturn vi.fn(async () => json({}));\n}\nvi.stubGlobal('fetch', held());",
		"const held = () =>\n\tvi.fn(async () => fakeApi({}));\nvi.stubGlobal('fetch', held());",
		// A function of the test that returns a fake of `fakeApi` only on one path.
		"function held(on: boolean) {\n\tif (on) {\n\t\treturn fakeApi({});\n\t}\n\treturn vi.fn();\n}\nvi.stubGlobal('fetch', held(true));",
		"function held(on: boolean) {\n\tif (on) {\n\t\treturn vi.fn();\n\t}\n\treturn fakeApi({});\n}\nvi.stubGlobal('fetch', held(true));",
		"function held(on: boolean) {\n\tif (on) return vi.fn();\n\treturn fakeApi({});\n}\nvi.stubGlobal('fetch', held(true));",
		// A function of the test that calls `fakeApi` and returns nothing.
		"function held() {\n\tfakeApi({});\n}\nvi.stubGlobal('fetch', held());",
		// A function of the test that returns a name it gives a fake of its own, first or later.
		"function held() {\n\tconst api = vi.fn();\n\treturn api;\n}\nvi.stubGlobal('fetch', held());",
		"function held() {\n\tlet api = fakeApi({});\n\tapi = vi.fn();\n\treturn api;\n}\nvi.stubGlobal('fetch', held());",
		"vi.stubGlobal('fetch', fetchMock);",
		'globalThis.fetch = async () => json({});',
		"vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({}));"
	])('finds a fetch of a test’s own, however it is written: %s', (source) => {
		expect(ownFakes(source)).toHaveLength(1);
	});

	it.each([
		"vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/x': () => [] }));",
		"vi.stubGlobal(\n\t'fetch',\n\tfakeApi(recording(routes, sent))\n);",
		"const api = fakeApi();\nvi.stubGlobal('fetch', api);",
		"const fetchMock = await fakeApi({});\nvi.stubGlobal('fetch', fetchMock);",
		"let fetchMock: ReturnType<typeof fakeApi>;\nfetchMock = fakeApi({});\nvi.stubGlobal('fetch', fetchMock);",
		"function routes() {\n\treturn fakeApi({});\n}\nvi.stubGlobal('fetch', routes());",
		"const routes = (more: Routes = {}) =>\n\tfakeApi({ ...masterData(), ...more });\nconst api = routes();\nvi.stubGlobal('fetch', api);",
		// A function of the test that builds its fake through another one.
		"function base() {\n\treturn fakeApi({});\n}\nfunction page() {\n\treturn base();\n}\nvi.stubGlobal('fetch', page());",
		// A function of the test that returns the name it gave its fake of `fakeApi`.
		"function page() {\n\tconst api = fakeApi({});\n\tvi.stubGlobal('fetch', api);\n\treturn api;\n}\npage();",
		"function page() {\n\tconst api = fakeApi({});\n\treturn api;\n}\nvi.stubGlobal('fetch', page());",
		// A `return` in a route is the route's, in the fake and before it.
		"function page() {\n\treturn fakeApi({\n\t\t'GET /api/v1/x': () => {\n\t\t\treturn [];\n\t\t}\n\t});\n}\nvi.stubGlobal('fetch', page());",
		"function page() {\n\tconst routes = {\n\t\t'GET /api/v1/x': () => {\n\t\t\treturn [];\n\t\t},\n\t\tasync 'GET /api/v1/y'() {\n\t\t\treturn [];\n\t\t}\n\t};\n\treturn fakeApi(routes);\n}\nvi.stubGlobal('fetch', page());",
		// Every path of a function of the test gives a fake of `fakeApi`.
		"function page(on: boolean) {\n\tif (on) {\n\t\treturn fakeApi({});\n\t}\n\treturn fakeApi({ ...masterData() });\n}\nvi.stubGlobal('fetch', page(true));",
		"const calls = vi.fn();\nvi.stubGlobal('fetch', fakeApi({}, calls));"
	])('leaves a fetch that is a fake of `fakeApi` alone, however it is named: %s', (source) => {
		expect(ownFakes(source)).toEqual([]);
	});

	it('follows a name imported from `lib/testing` to what its export builds', () => {
		const use = (name: string) =>
			`import { ${name} } from '#lib/testing/documents.ts';\nvi.stubGlobal('fetch', ${name}({}));`;
		const archive = 'export function archiveApi() {\n\treturn fakeApi({});\n}';
		// An export that returns a fake of `fakeApi`, directly and through another file.
		expect(ownFakes(use('archiveApi'), { '/src/lib/testing/documents.ts': archive })).toEqual([]);
		expect(
			ownFakes(use('again'), {
				'/src/lib/testing/documents.ts':
					"import { archiveApi } from './archive.ts';\nexport function again() {\n\treturn archiveApi();\n}",
				'/src/lib/testing/archive.ts': archive
			})
		).toEqual([]);
		// An export that does not, and a file that is not there.
		expect(
			ownFakes(use('archiveApi'), {
				'/src/lib/testing/documents.ts':
					'export function archiveApi() {\n\treturn vi.fn(async () => json({}));\n}'
			})
		).toHaveLength(1);
		expect(ownFakes(use('archiveApi'), {})).toHaveLength(1);
	});

	it('is set to no fetch of a test’s own, but in the tests that need one', () => {
		const own = Object.entries(tests)
			.filter(([, source]) => ownFakes(source).length > 0)
			.map(([path]) => path)
			.sort();
		// What is read: a floor under it, so that a pattern that finds nothing fails.
		expect(Object.keys(tests).length).toBeGreaterThan(200);
		expect(Object.keys(testing).length).toBeGreaterThan(10);
		expect(
			Object.values(tests).filter((source) => /\bstubGlobal\(\s*'fetch'/.test(source)).length
		).toBeGreaterThan(100);
		expect(own).toEqual([...OWN.keys()].sort());
	});
});
