import { render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { shareAddress, sharePath } from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import { intakeOf } from '#lib/intake.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { keepShare } from '#lib/shared-files.ts';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { uploads } from '#lib/upload.svelte.ts';
import SharedWaiting from './SharedWaiting.svelte';

const FIRST = '0b0e7c1e-2f2a-4d67-9a43-6f1f0c2d9e11';
const SECOND = '1c1f8d2f-3a3b-4e78-8b54-7a2a1d3e0f22';
const pdf = (name: string) => new File([name], name, { type: 'application/pdf' });
/** A file of jsdom, as its forms want one (`fakeCaches`). */
const sent = pdf('eins.pdf');

describe('the note of shared files that wait', () => {
	beforeEach(() => {
		fakeCaches();
		signIn('user', { id: 'u1' });
	});
	afterEach(() => {
		uploads.reset();
		session.clear();
	});

	it('counts them and leads to their page', async () => {
		await keepShare(FIRST, [pdf('eins.pdf')]);
		const { unmount } = render(SharedWaiting);
		expect((await screen.findByRole('status')).textContent).toContain(m.share_waiting_one());
		expect(screen.getByRole('link', { name: m.view_pane() }).getAttribute('href')).toBe(
			sharePath(BASE)
		);
		unmount();

		await keepShare(SECOND, [pdf('zwei.pdf'), pdf('drei.pdf')]);
		render(SharedWaiting);
		expect((await screen.findByRole('status')).textContent).toContain(
			m.share_waiting({ count: 3 })
		);
	});

	it('is not there where nothing waits', async () => {
		render(SharedWaiting);
		await settled();
		expect(screen.queryByRole('status')).toBeNull();
	});

	it('leaves out what the list of the uploads names, until that is dismissed', async () => {
		const uploading = held();
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents': uploading.route }));
		await keepShare(FIRST, [pdf('eins.pdf')]);
		render(SharedWaiting);
		await screen.findByRole('status');

		uploads.add(intakeOf([sent]), { again: shareAddress(BASE, FIRST, 0) });
		await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
		await waitFor(() => expect(uploading.asked).toBe(1));
		uploading.answer(problem(500));
		await waitFor(() => expect(uploads.active).toBe(false));
		// The list says that it failed, with the way back to the share.
		expect(screen.queryByRole('status')).toBeNull();

		uploads.dismiss();
		await screen.findByRole('status');
	});
});
