// The note of a newer Lekto above the tabs of the page System: for admins only, while the release
// is newer than the running one (.knowledge/closed/update-notifier-fas.md).
import { render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatMoment } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, json } from '#lib/testing/api.ts';
import UpdateNotice from './UpdateNotice.svelte';

const RELEASE = 'https://github.com/lektohq/lekto/releases/tag/v0.16.0';

function version(update_available: boolean) {
	return {
		lekto_version: '0.15.6',
		api_version: '0.2',
		update_check: true,
		checked_at: '2026-11-21T21:00:00Z',
		latest: { version: '0.16.0', published_at: '2026-11-19T20:12:00Z', url: RELEASE },
		update_available
	};
}

afterEach(() => {
	session.clear();
});

describe('the note of a newer Lekto', () => {
	it('tells an admin of the new version, from when and as of when, with a link to its notes', async () => {
		signIn('admin');
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/version': () => json(version(true)) }));
		render(UpdateNotice);
		expect(await screen.findByText(m.update_title({ version: '0.16.0' }))).toBeTruthy();
		const link = screen.getByRole('link', { name: m.update_release_notes() });
		expect(link.getAttribute('href')).toBe(RELEASE);
		expect(link.getAttribute('target')).toBe('_blank');
		const { checked_at, latest } = version(true);
		expect(
			screen.getByText(
				m.update_meta({
					running: '0.15.6',
					published: formatDate(latest.published_at),
					checked: formatMoment(checked_at)
				})
			)
		).toBeTruthy();
	});

	it('shows nothing without news', async () => {
		signIn('admin');
		const fetchMock = fakeApi({ 'GET /api/v1/version': () => json(version(false)) });
		vi.stubGlobal('fetch', fetchMock);
		render(UpdateNotice);
		await waitFor(() => expect(fetchMock).toHaveBeenCalled());
		// Once the answer is read and drawn: asking alone shows nothing yet either way.
		await fetchMock.mock.results[0].value;
		await settled();
		expect(screen.queryByRole('status')).toBeNull();
	});

	it('shows a user nothing and does not ask', async () => {
		signIn('user');
		const fetchMock = fakeApi({ 'GET /api/v1/version': () => json(version(true)) });
		vi.stubGlobal('fetch', fetchMock);
		render(UpdateNotice);
		await Promise.resolve();
		expect(fetchMock).not.toHaveBeenCalled();
		expect(screen.queryByRole('status')).toBeNull();
	});
});
