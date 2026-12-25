import { render } from '@testing-library/svelte';
import { flushSync } from 'svelte';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import DocumentStateMarks from '#lib/components/DocumentStateMarks.svelte';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import { serverDay, ServerDay } from './server-day.svelte.ts';
import { retentionOf } from '#lib/testing/documents.ts';
import { elapse, FAR_EAST, fakeTime, fixedDate } from '#lib/testing/time.ts';

// 11:00 UTC on 15 December: the 16th on Kiritimati, the 15th in Berlin and New York.
const MOMENT = '2026-12-15T11:00:00Z';

describe('ServerDay', () => {
	it('counts today in the server’s zone, the browser’s only until that is known', () => {
		fixedDate(MOMENT, FAR_EAST);
		const day = new ServerDay();
		expect(day.today()).toBe('2026-12-16');
		day.set('Europe/Berlin');
		expect(day.today()).toBe('2026-12-15');
	});

	it('loads the zone of the rules by date once', async () => {
		fixedDate(MOMENT, FAR_EAST);
		const api = fakeApi({
			'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'America/New_York' })
		});
		vi.stubGlobal('fetch', api);
		const day = new ServerDay();
		await Promise.all([day.load(), day.load()]);
		await day.load();
		expect(calls(api)).toEqual(['GET /api/v1/rules/dates']);
		expect(day.zone).toBe('America/New_York');
		expect(day.today()).toBe('2026-12-15');
	});

	it('keeps the browser’s zone where it cannot load the server’s, and asks again later', async () => {
		fixedDate(MOMENT, FAR_EAST);
		const api = fakeApi({ 'GET /api/v1/rules/dates': () => problem(500) });
		vi.stubGlobal('fetch', api);
		const day = new ServerDay();
		await day.load();
		expect(day.today()).toBe('2026-12-16');
		await day.load();
		expect(calls(api)).toHaveLength(2);
	});

	it('keeps the browser’s zone where it does not know the one the server names, and says so once', async () => {
		fixedDate(MOMENT, FAR_EAST);
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const api = fakeApi({
			'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'Factory' })
		});
		vi.stubGlobal('fetch', api);
		const day = new ServerDay();
		await day.load();
		expect(day.zone).toBeNull();
		expect(day.today()).toBe('2026-12-16');
		day.set('localtime');
		expect(day.today()).toBe('2026-12-16');
		expect(warn).toHaveBeenCalledTimes(1);
		warn.mockRestore();
	});

	it('goes on with the day where the view reads it, at midnight and when a hidden tab shows again', async () => {
		fakeTime();
		vi.setSystemTime(new Date('2026-12-24T22:50:00Z')); // ten to midnight in Berlin
		let shows: DocumentVisibilityState = 'visible';
		vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => shows);
		const show = (state: DocumentVisibilityState) => {
			shows = state;
			document.dispatchEvent(new Event('visibilitychange'));
		};
		const day = new ServerDay();
		day.set('Europe/Berlin');
		const shown: string[] = [];
		const stop = $effect.root(() => {
			const today = $derived(day.today());
			$effect(() => {
				shown.push(today);
			});
		});
		onTestFinished(stop);
		flushSync();
		await elapse(9 * 60_000);
		expect(shown).toEqual(['2026-12-24']);
		await elapse(2 * 60_000);
		expect(shown).toEqual(['2026-12-24', '2026-12-25']);
		show('hidden');
		await elapse(24 * 3_600_000);
		expect(shown).toHaveLength(2);
		show('visible');
		await elapse(0);
		expect(shown).toEqual(['2026-12-24', '2026-12-25', '2026-12-26']);
	});

	it('draws the marks of a document kept until a day when the server’s zone is unknown', () => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		serverDay.set('Factory');
		try {
			expect(() =>
				render(DocumentStateMarks, {
					document: {
						resubmission: null,
						retention: retentionOf(),
						hidden: null
					}
				})
			).not.toThrow();
		} finally {
			serverDay.set('Europe/Berlin');
			warn.mockRestore();
		}
	});
});
