import { waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { signIn } from '#lib/testing/session.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { events, NODE_EVENTS } from '#lib/events.svelte.ts';
import { summaryOf } from '#lib/testing/documents.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { elapse, fakeTime } from '#lib/testing/time.ts';
import { badgeLabel, badgeText, badgeTone, inbox } from './inbox.svelte.ts';
import { calls, fakeApi, held } from '#lib/testing/api.ts';

const summary = summaryOf;

describe('inbox badge', () => {
	it.each([
		[{ intervene: 1, review: 2, new: 3 }, 'red'],
		[{ review: 1, new: 3, processing: 1 }, 'yellow'],
		[{ new: 2 }, 'green'],
		[{ processing: 2 }, 'grey']
	] as const)('takes the colour of the worst lane in %o', (counts, tone) => {
		expect(badgeTone(summary(counts))).toBe(tone);
	});

	it('shows nothing while nothing is open', () => {
		expect(badgeTone(summary({ done: 4 }))).toBeNull();
		expect(badgeTone(null)).toBeNull();
	});

	it('names what is in it', () => {
		expect(badgeLabel(summary({ intervene: 1, review: 2, new: 1, processing: 1 }))).toBe(
			[
				m.inbox_badge_total({ count: 5 }),
				m.inbox_badge_red({ count: 1 }),
				m.inbox_badge_yellow({ count: 2 }),
				m.inbox_badge_new({ count: 1 }),
				m.inbox_badge_processing({ count: 1 })
			].join(', ')
		);
		expect(badgeLabel(summary({ new: 3 }))).toBe(
			`${m.inbox_badge_total({ count: 3 })}, ${m.inbox_badge_new({ count: 3 })}`
		);
	});

	it('writes its numbers as the language does', () => {
		const before = getLocale();
		setLocale('de', { reload: false });
		try {
			expect(badgeLabel(summary({ new: 12345 }))).toBe('12.345 im Posteingang, 12.345 neu');
		} finally {
			setLocale(before, { reload: false });
		}
	});

	it('cuts a long number short', () => {
		expect(badgeText(7)).toBe('7');
		expect(badgeText(99)).toBe('99');
		expect(badgeText(100)).toBe('99+');
		expect(badgeText(1234)).toBe('99+');
	});
});

describe('inbox summary', () => {
	let api = fakeApi();

	beforeEach(() => {
		signIn('admin', { id: 'admin', username: 'admin' });
		api = fakeApi({ 'GET /api/v1/inbox/summary': () => summary({ review: 1 }) });
		vi.stubGlobal('fetch', api);
	});

	afterEach(() => {
		inbox.stop();
		scope.set(false);
		session.clear();
	});

	it('is fetched for the scope chosen', async () => {
		scope.set(true);
		await inbox.refresh();
		expect(calls(api)[0]).toBe('GET /api/v1/inbox/summary?all_users=true');
		expect(inbox.open).toBe(1);
		expect(inbox.summary?.worst_lane).toBe('yellow');
	});

	it('counts the caller’s own inbox for the app’s icon, whatever the scope', async () => {
		// The counter may count everyone's; the icon carries what a notification sets.
		api = fakeApi({
			'GET /api/v1/inbox/summary': (_, url) =>
				summary({ review: url.searchParams.has('all_users') ? 7 : 2 })
		});
		vi.stubGlobal('fetch', api);
		scope.set(true);
		await inbox.refresh();
		expect(inbox.open).toBe(7);
		expect(inbox.own).toBe(2);
		expect(calls(api)).toEqual([
			'GET /api/v1/inbox/summary?all_users=true',
			'GET /api/v1/inbox/summary'
		]);

		// The caller's own scope: one request, the same number.
		scope.set(false);
		api.mockClear();
		await inbox.refresh();
		expect(inbox.own).toBe(2);
		expect(calls(api)).toEqual(['GET /api/v1/inbox/summary']);
	});

	it('forgets all of it with the one who signs out', async () => {
		await inbox.refresh();
		api.mockRejectedValue(new TypeError('Failed to fetch'));
		await inbox.refresh();
		expect([inbox.summary?.review, inbox.own, inbox.failure]).toEqual([
			1,
			1,
			expect.any(TypeError)
		]);
		inbox.stop();
		expect([inbox.summary, inbox.own, inbox.failure]).toEqual([null, null, null]);
	});

	it('drops the answer for the scope that was left, however late it comes', async () => {
		const late = held();
		api = fakeApi({
			'GET /api/v1/inbox/summary': (_, url) =>
				url.searchParams.has('all_users') ? late.route() : summary({ review: 1 })
		});
		vi.stubGlobal('fetch', api);
		scope.set(true);
		const first = inbox.refresh();
		await waitFor(() => expect(late.asked).toBe(1));
		scope.set(false);
		await inbox.refresh();
		late.answer(summary({ review: 7 }));
		await first;
		expect([inbox.open, inbox.own]).toEqual([1, 1]);
	});

	it('takes nothing of an answer that comes after signing out', async () => {
		const late = held();
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/inbox/summary': late.route }));
		const first = inbox.refresh();
		await waitFor(() => expect(late.asked).toBe(1));
		inbox.stop();
		late.answer(summary({ review: 7 }));
		await first;
		expect([inbox.summary, inbox.own]).toEqual([null, null]);
	});

	it('is not fetched for what only says how far a document has come', async () => {
		fakeTime();
		const send = streamEvents();
		onTestFinished(() => events.stop());
		inbox.start();
		await elapse(0);
		const before = calls(api).length;
		for (const type of NODE_EVENTS) send(type, { document_id: 'd1' });
		await elapse(10_000);
		expect(calls(api)).toHaveLength(before);
	});

	it('keeps the last summary while the server cannot be reached', async () => {
		await inbox.refresh();
		expect(inbox.open).toBe(1);
		api.mockRejectedValue(new TypeError('Failed to fetch'));
		await expect(inbox.refresh()).resolves.toBeUndefined();
		expect(inbox.open).toBe(1);
		// It remembers why, for who has nothing to show without it (the overview's tile).
		expect(inbox.failure).toBeInstanceOf(TypeError);
	});

	it.each(['document.filed', 'document.review_required', 'document.confirmed'])(
		'is fetched again after %s, also the only event of a green document',
		async (type) => {
			fakeTime();
			const send = streamEvents();
			onTestFinished(() => events.stop());
			inbox.start();
			await elapse(0);
			const before = calls(api).length;
			send(type, { document_id: 'd1' });
			await elapse(2_000);
			expect(calls(api)).toHaveLength(before + 1);
		}
	);

	it('is fetched every few seconds while events come without a pause', async () => {
		fakeTime();
		const send = streamEvents();
		onTestFinished(() => events.stop());
		inbox.start();
		await elapse(0);
		const before = calls(api).length;
		for (let at = 0; at < 7000; at += 200) {
			send('document.filed', { document_id: 'd1' });
			await elapse(200);
		}
		await elapse(10_000);
		expect(calls(api)).toHaveLength(before + 3);
	});

	it('is followed once, however often it is started', async () => {
		fakeTime();
		const send = streamEvents();
		onTestFinished(() => events.stop());
		inbox.start();
		inbox.start();
		await elapse(0);
		expect(calls(api)).toHaveLength(1);
		inbox.stop();
		send('document.filed', { document_id: 'd1' });
		window.dispatchEvent(new Event('focus'));
		await elapse(10_000);
		expect(calls(api)).toHaveLength(1);
	});

	it('is not fetched for a window that is out of view, nor after signing out', async () => {
		fakeTime();
		const send = streamEvents();
		onTestFinished(() => events.stop());
		inbox.start();
		await elapse(0);
		const before = calls(api).length;
		const view = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		document.dispatchEvent(new Event('visibilitychange'));
		await elapse(10_000);
		expect(calls(api)).toHaveLength(before);
		view.mockRestore();
		send('document.filed', { document_id: 'd1' }); // waits for its pause
		inbox.stop();
		await elapse(10_000);
		expect(calls(api)).toHaveLength(before);
	});

	it('is fetched at once, and once, when the window comes back into view', async () => {
		fakeTime();
		const send = streamEvents();
		onTestFinished(() => events.stop());
		inbox.start();
		await elapse(0);
		const before = calls(api).length;
		send('document.filed', { document_id: 'd1' });
		document.dispatchEvent(new Event('visibilitychange'));
		window.dispatchEvent(new Event('focus'));
		await elapse(0);
		expect(calls(api)).toHaveLength(before + 1);
		await elapse(10_000);
		expect(calls(api)).toHaveLength(before + 1);
		// By either of the two alone: another tab has the focus, or a window beside this one.
		for (const back of [
			() => document.dispatchEvent(new Event('visibilitychange')),
			() => window.dispatchEvent(new Event('focus'))
		]) {
			const now = calls(api).length;
			back();
			await elapse(0);
			expect(calls(api)).toHaveLength(now + 1);
		}
	});
});
