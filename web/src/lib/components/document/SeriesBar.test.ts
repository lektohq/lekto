import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi } from '#lib/testing/api.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { settled } from '#lib/testing/time.ts';
import SeriesBar from './SeriesBar.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const neighbour = (id: string, day: string) => ({
	id,
	title: `Abschlag ${day}`,
	document_date: day
});

function serve(place: unknown) {
	vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/d2/series': () => place }));
}

describe('SeriesBar', () => {
	it('steps to the documents before and after it, each in the Beam', async () => {
		goTo('/ui/documents/d2');
		serve({
			number: null,
			cadence: 'monthly',
			documents: 3,
			previous: neighbour('d1', '2026-07-15'),
			next: neighbour('d3', '2026-09-15'),
			next_date: null,
			next_period: null,
			state: null
		});
		render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'Abschlag August' } });
		const previous = await screen.findByRole('button', { name: m.series_previous() });
		expect(screen.getByText(m.series_title())).toBeTruthy();
		await userEvent.setup().click(previous);
		await waitFor(() =>
			expect(testPage.state.beam).toMatchObject({ ids: ['d1'], from: 'Abschlag August' })
		);
	});

	it('says for the newest when the next is due, and nothing for one in no series', async () => {
		serve({
			number: null,
			cadence: 'monthly',
			documents: 3,
			previous: neighbour('d1', '2026-08-15'),
			next: null,
			next_date: '2026-10-15',
			next_period: null,
			state: 'soon'
		});
		const { unmount } = render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		expect(
			await screen.findByText(m.series_expected({ date: formatDate('2026-10-15') }))
		).toBeTruthy();
		expect(screen.getByRole('button', { name: m.series_next() }).hasAttribute('disabled')).toBe(
			true
		);
		unmount();
		serve(null);
		const { container } = render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		await settled();
		expect(container.textContent?.trim()).toBe('');
	});
});
