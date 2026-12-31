// The inbox on the overview: how much is open, and its lanes.
import { render, screen, within } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { summaryOf } from '#lib/testing/documents.ts';
import InboxTile from './InboxTile.svelte';

const tile = () => within(screen.getByRole('region', { name: m.nav_inbox() }));

afterEach(() => inbox.stop());

describe('InboxTile', () => {
	it('shows only the lanes that hold something', () => {
		inbox.summary = summaryOf({ review: 7, processing: 1 });
		render(InboxTile);
		const lanes = tile().getAllByRole('listitem');
		expect(lanes).toHaveLength(1);
		expect(lanes[0].textContent).toContain(m.overview_lane_yellow({ count: formatNumber(7) }));
	});

	it('keeps on a phone the words of a lane and of the way there for a screen reader', () => {
		inbox.summary = summaryOf({ intervene: 2 });
		render(InboxTile);
		for (const words of [m.overview_lane_red({ count: formatNumber(2) }), m.overview_inbox_go()])
			expect(tile().getByText(words).className.split(' '), words).toContain('max-sm:sr-only');
	});
});
