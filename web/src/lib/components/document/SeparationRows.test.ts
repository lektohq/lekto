import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Separation } from '#lib/separation.ts';
import { fakeApi } from '#lib/testing/api.ts';
import { documentOf } from '#lib/testing/documents.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import SeparationRows from './SeparationRows.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

/** What stands beside `term`. */
const beside = (term: string) => screen.getByText(term).nextElementSibling?.textContent?.trim();

describe('SeparationRows', () => {
	it('names the sheets it found, and the other codes apart from them', () => {
		render(SeparationRows, {
			separation: {
				kind: 'looked',
				pages: 4,
				sheets: [3],
				separators: ['PATCH T'],
				codes: [
					{ page: 1, format: 'QR Code', separator: false },
					{ page: 3, format: 'Code 128', separator: true }
				],
				parts: 2,
				version: 2,
				splitOff: []
			}
		});
		expect(beside(m.details_separate_found())).toBe(
			m.details_separate_sheet({ page: '3', format: 'Code 128' })
		);
		expect(beside(m.details_separate_other())).toBe(
			m.details_separate_other_code({ format: 'QR Code', page: '1' })
		);
	});

	it('says why it did not look at a new version, and how that came where it is known', async () => {
		const version = (version: number | null): Separation => ({
			kind: 'new_version',
			version,
			how: 'edited'
		});
		const { rerender } = render(SeparationRows, { separation: version(2) });
		const why = m.details_separate_why_new_version();
		expect(beside(m.details_separate_why())).toBe(
			`${why} ${m.details_separate_version_edited({ version: '2' })}`
		);
		await rerender({ separation: version(null) });
		expect(beside(m.details_separate_why())).toBe(why);
	});

	it('names the document pages were split off by its title now, shown in the Beam', async () => {
		goTo('/ui/documents/doc-1');
		const now = documentOf({ id: 'doc-9', title: 'Mietvertrag' });
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/doc-9': () => now }));
		const separation = { kind: 'split', from: 'doc-9', title: 'scan_0412' } as const;
		render(SeparationRows, { separation });
		// The title of then until the answer.
		expect(screen.getByText(quoted('scan_0412'))).toBeTruthy();
		await userEvent.click(
			await screen.findByRole('button', { name: m.beam_open_named({ title: 'Mietvertrag' }) })
		);
		expect(testPage.state.beam).toMatchObject({ ids: ['doc-9'], from: m.tab_processing() });
	});
});
