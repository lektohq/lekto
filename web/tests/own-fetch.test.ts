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

/** Whether a call of `name` in the source gives a fake of `fakeApi`: `fakeApi` itself, what
 * `lib/testing` exports, or a function of the source that calls one of these. */
function builds(source: string, name: string, seen: string[] = []): boolean {
	if (name === 'fakeApi') return true;
	if (seen.includes(name)) return false;
	if (new RegExp(`import\\s*\\{[^}]*\\b${name}\\b[^}]*\\}\\s*from\\s*'#lib/testing/`).test(source))
		return true;
	const body = declared(source, name);
	if (body === null) return false;
	return [...body.matchAll(new RegExp(`\\b(${NAME})\\(`, 'g'))].some(
		(call) => call[1] !== name && builds(source, call[1], [...seen, name])
	);
}

/** What the source sets `fetch` to that is not shown to be a fake of `fakeApi`: anything but a
 * call that builds one, or a name that is only ever set to such a call. */
function ownFakes(source: string): string[] {
	const found: string[] = [];
	for (const site of source.matchAll(/\bstubGlobal\(\s*'fetch',\s*([\s\S]{0,80})/g)) {
		const argument = site[1];
		const shown = argument.split('\n')[0].trim();
		const call = new RegExp(`^(${NAME})\\(`).exec(argument);
		if (call) {
			if (!builds(source, call[1])) found.push(shown);
			continue;
		}
		const name = new RegExp(`^(${NAME})\\s*\\)`).exec(argument);
		if (!name) {
			found.push(shown);
			continue;
		}
		// Every value the name is given, where it is declared and after.
		const values = [
			...source.matchAll(
				new RegExp(`\\b${name[1]}\\s*(?::[^=\\n]+)?=(?![=>])\\s*(?:await\\s+)?([^\\n]*)`, 'g')
			)
		].map((given) => given[1]);
		const fake = (value: string) => {
			const made = new RegExp(`^(${NAME})\\(`).exec(value);
			return made !== null && builds(source, made[1]);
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
		"import { archiveApi } from '#lib/testing/documents.ts';\nvi.stubGlobal('fetch', archiveApi({}));",
		"const calls = vi.fn();\nvi.stubGlobal('fetch', fakeApi({}, calls));"
	])('leaves a fetch that is a fake of `fakeApi` alone, however it is named: %s', (source) => {
		expect(ownFakes(source)).toEqual([]);
	});

	it('is set to no fetch of a test’s own, but in the tests that need one', () => {
		const own = Object.entries(tests)
			.filter(([, source]) => ownFakes(source).length > 0)
			.map(([path]) => path)
			.sort();
		// What is read: a floor under it, so that a pattern that finds nothing fails.
		expect(Object.keys(tests).length).toBeGreaterThan(200);
		expect(
			Object.values(tests).filter((source) => /\bstubGlobal\(\s*'fetch'/.test(source)).length
		).toBeGreaterThan(100);
		expect(own).toEqual([...OWN.keys()].sort());
	});
});
