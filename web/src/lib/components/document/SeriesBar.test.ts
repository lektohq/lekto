import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, type Route, held, inTurn, noAnswer, problem } from '#lib/testing/api.ts';
import { streamEvents } from '#lib/testing/events.ts';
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

function serve(series: Route) {
	vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/d2/series': series }));
}

describe('SeriesBar', () => {
	afterEach(() => events.stop());

	it('steps to the documents before and after it, each in the Beam', async () => {
		goTo('/ui/documents/d2');
		serve(() => ({
			number: null,
			cadence: 'monthly',
			documents: 3,
			previous: neighbour('d1', '2026-07-15'),
			next: neighbour('d3', '2026-09-15'),
			next_date: null,
			next_period: null,
			state: null
		}));
		render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'Abschlag August' } });
		const previous = await screen.findByRole('button', { name: m.series_previous() });
		expect(screen.getByText(m.series_title())).toBeTruthy();
		await userEvent.setup().click(previous);
		await waitFor(() =>
			expect(testPage.state.beam).toMatchObject({ ids: ['d1'], from: 'Abschlag August' })
		);
	});

	it('shows nothing of the document before while the series of the next is read', async () => {
		serve(() => ({
			number: null,
			cadence: 'monthly',
			documents: 3,
			previous: neighbour('d1', '2026-07-15'),
			next: null,
			next_date: null,
			next_period: null,
			state: null
		}));
		const { rerender } = render(SeriesBar, { documentId: 'd2', documentTitle: 'x' });
		expect(await screen.findByText(m.series_title())).toBeTruthy();
		vi.stubGlobal('fetch', fakeApi({}, noAnswer));
		await rerender({ documentId: 'd4' });
		expect(screen.queryByText(m.series_title())).toBeNull();
	});

	it('says for the newest when the next is due, and nothing for one in no series', async () => {
		serve(() => ({
			number: null,
			cadence: 'monthly',
			documents: 3,
			previous: neighbour('d1', '2026-08-15'),
			next: null,
			next_date: '2026-10-15',
			next_period: null,
			state: 'soon'
		}));
		const { unmount } = render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		expect(
			await screen.findByText(m.series_expected({ date: formatDate('2026-10-15') }))
		).toBeTruthy();
		expect(screen.getByRole('button', { name: m.series_next() }).hasAttribute('disabled')).toBe(
			true
		);
		unmount();
		serve(() => null);
		const { container } = render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		await settled();
		expect(container.textContent?.trim()).toBe('');
	});

	it.each([
		['overdue', () => m.series_overdue({ date: formatDate('2019-10-15') })],
		['ended', () => m.series_ended()]
	] as const)('expects no next of a series that is %s', async (state, said) => {
		serve(() => ({
			number: null,
			cadence: 'monthly',
			documents: 9,
			previous: neighbour('d1', '2019-08-15'),
			next: null,
			next_date: '2019-10-15',
			next_period: null,
			state
		}));
		render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		expect(await screen.findByText(said())).toBeTruthy();
	});

	it('keeps the newest read when the answer of an older one comes late', async () => {
		const place = (next_date: string) => ({
			number: null,
			cadence: 'monthly',
			documents: 3,
			previous: null,
			next: null,
			next_date,
			next_period: null,
			state: 'soon'
		});
		const late = held();
		serve(
			inTurn(
				() => place('2026-10-15'),
				late.route,
				() => place('2026-12-15')
			)
		);
		const emit = streamEvents();
		render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		await screen.findByText(m.series_expected({ date: formatDate('2026-10-15') }));
		emit('document.updated', { document_id: 'd2', fields: ['title'] });
		emit('document.updated', { document_id: 'd2', fields: ['contact_id'] });
		await screen.findByText(m.series_expected({ date: formatDate('2026-12-15') }));
		late.answer(place('2026-11-15'));
		await settled();
		expect(screen.getByText(m.series_expected({ date: formatDate('2026-12-15') }))).toBeTruthy();
		expect(screen.queryByText(m.series_expected({ date: formatDate('2026-11-15') }))).toBeNull();
	});

	it('reads anew for its own document only, and shows nothing old once that fails', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/d2/series': inTurn(
				() => ({
					number: null,
					cadence: 'monthly',
					documents: 9,
					previous: null,
					next: null,
					next_date: null,
					next_period: null,
					state: null
				}),
				() => problem(500)
			)
		});
		vi.stubGlobal('fetch', api);
		const emit = streamEvents();
		render(SeriesBar, { props: { documentId: 'd2', documentTitle: 'x' } });
		expect(await screen.findByText(m.series_title())).toBeTruthy();
		emit('document.updated', { document_id: 'd1', fields: ['contact_id'] });
		await settled(api);
		expect(calls(api)).toHaveLength(1);
		emit('document.updated', { document_id: 'd2', fields: ['contact_id'] });
		await waitFor(() => expect(screen.queryByText(m.series_title())).toBeNull());
	});
});
