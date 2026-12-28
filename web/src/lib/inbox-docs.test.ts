import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';
import { TAB_BAR } from './inbox-view.ts';

/** docs/use/inbox.md names the tabs of the inbox (`TAB_BAR`). */
const page = readFileSync(resolve(process.cwd(), '../docs/use/inbox.md'), 'utf8');

it('the page of the inbox names its tabs in the order of their keys', () => {
	const table = page.split('\n## Tabs\n')[1].split('\n## ')[0];
	const named = [...table.matchAll(/^\| \*\*(.+?)\*\* \|/gm)].map(([, name]) => name);
	const shown = TAB_BAR.map(({ label }) => label({}, { locale: 'en' }));
	expect(named, 'docs/use/inbox.md, "Tabs"').toEqual(shown);
});
