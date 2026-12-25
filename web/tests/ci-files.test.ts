// What the tests read outside `web/`, held to the CI: a test runs when one of these files changes,
// alone or beside others. The script of the job `changes` (`.github/workflows/ci.yml`) itself says
// what it starts, with a `git` that names the changed files.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { tests } from './sources.ts';

const workflow = readFileSync(resolve(process.cwd(), '../.github/workflows/ci.yml'), 'utf8');

/** The script of the job `changes`. */
const script = workflow
	.split('\n      - id: diff\n')[1]
	.split('        run: |\n')[1]
	.split(/\n(?= {0,9}\S)/)[0];

/** The tests of the web UI that the job `guards` names. */
const guards = /pnpm exec vitest run (.+)/.exec(workflow)?.[1].split(' ') ?? [];

/** What a pull request that changes `files` starts, as `web=true`. */
function startedBy(...files: string[]): string[] {
	const run = `
		git() { [ "$1" != diff ] || echo "$CHANGED"; }
		GITHUB_OUTPUT=$(mktemp)
		trap 'rm "$GITHUB_OUTPUT"' EXIT
		(${script}) > /dev/null
		cat "$GITHUB_OUTPUT"`;
	const env = {
		...process.env,
		CHANGED: files.join('\n'),
		BASE: 'main',
		EVENT: 'pull_request',
		DRAFT: 'false'
	};
	return execFileSync('bash', ['-ec', run], { env, encoding: 'utf8' }).split('\n');
}

const guarding = import.meta.glob<string>('/tests/*.test.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});

/** Each file outside `web/` that a test reads, with the test. */
const reads = Object.entries({ ...tests, ...guarding }).flatMap(([path, source]) =>
	[...source.matchAll(/resolve\(process\.cwd\(\), '\.\.\/([^']+)'\)/g)].map(
		([, file]) => [file, path.slice(1)] as const
	)
);

describe('a file outside web/ that a test reads', () => {
	it('is found, and what the CI starts for a change', () => {
		expect(reads.map(([file]) => file)).toContain('docs/use/keyboard.md');
		expect(guards).toContain('tests/design-system.test.ts');
		expect(startedBy('web/src/app.css')).toContain('web=true');
		expect(startedBy('docs/use/trash.md')).not.toContain('guards_web=true');
		expect(startedBy('docs/use/trash.md', 'LICENSE')).not.toContain('web=true');
	});

	it.each(reads)('%s starts %s when it changes alone', (file, test) => {
		const started = startedBy(file);
		if (started.includes('web=true')) return;
		expect(started).toContain('guards_web=true');
		expect(guards, 'the job `guards`').toContain(test);
	});

	it.each(reads)('%s starts %s when it changes with other files', (file) => {
		expect(startedBy(file, 'LICENSE')).toContain('web=true');
	});
});
