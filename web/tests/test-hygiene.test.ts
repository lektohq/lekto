// Rules about the tests and the code of the web UI themselves (web/README.md, "Tests"): how a test
// waits, answers the API and takes what every test needs, the prefix of the API in one place, and
// no trace of a review in this repository.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';
import { line, offenders, overFiles, testing, tests } from './sources.ts';
import thisFile from './test-hygiene.test.ts?raw';

describe('the tests', () => {
	it('are found', () => {
		expect(Object.keys(tests).length).toBeGreaterThan(200);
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
		expect(
			offenders((source) => fixedWaits(source)[0] ?? null, {
				files: { ...tests, ...testing, ...overFiles },
				// The samples above.
				except: ['/tests/test-hygiene.test.ts']
			})
		).toEqual([]);
	});

	it('waits a turn of the event loop through settled, or turn while answers are held', () => {
		const TURN = /new Promise(?:<\w+>)?\(\(?\w+\)?\s*=>\s*(?:setTimeout|setImmediate)\(/;
		expect(TURN.test('await new Promise((resolve) => setTimeout(resolve, 0));')).toBe(true);
		expect(TURN.test('const turn = () => new Promise<void>((done) => setTimeout(done));')).toBe(
			true
		);
		expect(TURN.test('setTimeout(() => leave(), 0);')).toBe(false);
		expect(offenders((source) => line(source, TURN), { files: tests })).toEqual([]);
	});

	it('waits as long as the setup says: with waitFor, on the fake clock with elapseUntil', () => {
		// What Vitest brings to wait gives up after a second, whatever `tests/setup.ts` says.
		const SHORT = /\bvi\s*\.\s*wait(?:For|Until)\(|\bexpect\s*\.\s*poll\(/;
		expect(SHORT.test('await vi.waitFor(() => expect(api).toHaveBeenCalled());')).toBe(true);
		expect(SHORT.test('await vi\n\t.waitUntil(() => done);')).toBe(true);
		expect(SHORT.test('await expect.poll(() => api.mock.calls).toHaveLength(1);')).toBe(true);
		expect(SHORT.test('await waitFor(() => expect(api).toHaveBeenCalled());')).toBe(false);
		expect(
			offenders((source) => line(source, SHORT), {
				files: { ...tests, ...testing },
				except: ['/src/lib/testing/time.ts']
			})
		).toEqual([]);
	});

	it('waits with left() for a layer to go, which takes along what closes with it', () => {
		// The question above a dialog hides it from a query by its role: gone it seems while both
		// still stand.
		const GONE =
			/\b(?:waitFor|elapseUntil)\(\s*(?:async )?\(\) =>\s*\{?\s*expect\([^;]*?queryByRole\(\s*'(?:alertdialog|dialog|listbox|menu)'[^;]*?\)\s*\)\.toBeNull\(\)/;
		for (const wait of [
			"await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());",
			"await waitFor(() =>\n\texpect(screen.queryByRole('menu', { name: 'More' })).toBeNull()\n);",
			"await elapseUntil(() => {\n\texpect(screen.queryByRole('alertdialog')).toBeNull();\n});"
		])
			expect(GONE.test(wait), wait).toBe(true);
		for (const other of [
			"await left('dialog');",
			"expect(screen.queryByRole('dialog')).toBeNull();",
			"await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeNull());",
			"await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());"
		])
			expect(GONE.test(other), other).toBe(false);
		expect(offenders((source) => GONE.exec(source)?.[0] ?? null, { files: tests })).toEqual([]);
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
		expect(offenders(typed, { files: tests })).toEqual([]);
	});

	it('answers a fake API in tests through lib/testing/api.ts, never by a json of its own', () => {
		expect(
			offenders(
				(source) =>
					/\bfunction json\(|Response\.json\(|new Response\(\s*JSON\.stringify\(/.exec(
						source
					)?.[0] ?? null,
				{ files: tests }
			)
		).toEqual([]);
	});

	it('builds a problem in tests as the API does, through lib/testing/api.ts', () => {
		const PROBLEM =
			/type: 'about:blank'|\btitle: '[^']*',\s*status: [45]\d\d|\bdetail: [^,}]+,\s*status: [45]\d\d|json\(\{\s*detail: [^}]*\},\s*[45]\d\d\)/;
		expect(PROBLEM.test("json({\n\ttitle: 'Conflict',\n\tstatus: 409\n}, 409)")).toBe(true);
		expect(PROBLEM.test("json({ detail: 'down' }, 500)")).toBe(true);
		expect(PROBLEM.test("problem(409, { detail: 'taken' })")).toBe(false);
		expect(
			offenders((source) => PROBLEM.exec(source)?.[0] ?? null, {
				files: tests,
				// The fake of a stale CSRF token; the builder's own test.
				except: ['/src/lib/api/fetch.test.ts', '/src/lib/testing/api.test.ts']
			})
		).toEqual([]);
	});

	it('answers in a fake API only what a test routes, never everything', () => {
		const EVERYTHING =
			/\bfetchMock\.mock(?:Implementation|ResolvedValue)\(|vi\.fn\(async \(\) =>\s*json\(/;
		expect(EVERYTHING.test('fetchMock.mockImplementation(async () => json({}));')).toBe(true);
		expect(EVERYTHING.test('vi.fn(async () =>\n\tjson({}))')).toBe(true);
		expect(EVERYTHING.test('fetchMock.mockResolvedValueOnce(json({}));')).toBe(false);
		expect(
			offenders((source) => EVERYTHING.exec(source)?.[0] ?? null, {
				files: tests,
				// The client's own test: one call each, its answer in order.
				except: ['/src/lib/api/fetch.test.ts']
			})
		).toEqual([]);
	});

	it('takes what every test needs from lib/testing and the setup, never from a copy', () => {
		// What stands once in `lib/testing` and the setup (`web/README.md`, "Layout"), by the trace a
		// copy of it leaves.
		const COPIES: Record<string, RegExp> = {
			'signIn (lib/testing/session.ts)': /session\.start\(\{\s*user:/,
			'navigation.ts (lib/testing)':
				/vi\.mock\('\$app\/navigation', \(\) => \(\{\s*(?:(?:goto|beforeNavigate|afterNavigate): vi\.fn\(\),?\s*)+\}\)\)/,
			'app-state.ts, app-navigation.ts (lib/testing)':
				/import\('#lib\/testing\/page-state\.svelte\.ts'\)\)\.(?:testPage|fakeGoto)/,
			'what a test leaves behind (tests/setup.ts, vite.config.ts)':
				/(?:after|before)Each\((?:async )?\(\) => (?:void )?(?:\{[^}]*)?(?:vi\.(?:unstubAllGlobals|restoreAllMocks|useRealTimers)|(?:local|session)Storage\.clear)\(\)/,
			'the pointer (tests/setup.ts)': /pointerEventsCheck|body\.style\.pointerEvents = /,
			'pdfjs.ts (lib/testing)': /\bgetViewport: \(\) => \(\{ width: 595,/,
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
			offenders(
				(source) => Object.entries(COPIES).find(([, copy]) => copy.test(source))?.[0] ?? null,
				{ files: tests }
			)
		).toEqual([]);
	});
});

describe('the code', () => {
	it('writes the API prefix once, beside the typed calls that need it as their type', () => {
		// `BASE_API` in `lib/api/base.ts`; `api.GET('/api/v1/…')` keeps the literal.
		const typed = (source: string) => {
			const bare = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/<!--[\s\S]*?-->/g, '');
			const hit = [...bare.matchAll(/['"`]\/api\/v1[^\n]*/g)].find(
				({ index }) => !/\.(?:GET|POST|PUT|PATCH|DELETE)\(\s*$/.test(bare.slice(0, index))
			);
			return hit?.[0] ?? null;
		};
		expect(offenders(typed, { except: ['/src/lib/api/base.ts'] })).toEqual([]);
	});

	it('carries no ID of a review finding in a test name, a comment or the code', () => {
		// An ID such as two capitals, an optional digit, a hyphen, an optional K and two digits points
		// to the why and when of an earlier review; those live in the vault only, not in this
		// repository. The same with one capital is an ID in a comment or the name of a test only:
		// in data, such as the number of a document, it is a value.
		const ID = /\b[A-Z]{2}\d?-K?\d{2}\b/;
		const SHORT = /\b[A-Z]\d?-K?\d{2}\b/;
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
		for (const other of ['UTF-8', 'ISO-27001', 'A4-120', 'AB123-45', 'ab1-05', 'SHA-256'])
			expect(carried(`// ${other}`), other).toBeNull();
		for (const [letter, number] of [
			['G', '03'],
			['S', '15'],
			['P3', '01'],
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
			'/tests/test-hygiene.test.ts': thisFile
		};
		// What is read: a floor under it, so that a pattern that finds nothing fails.
		expect(Object.keys(files).length).toBeGreaterThan(500);
		expect(Object.keys(files).some((path) => path.startsWith('/tests/e2e/'))).toBe(true);
		expect(
			offenders(carried, { files }),
			'The why and when of a change belong in the vault, not in a name.'
		).toEqual([]);
	});
});
