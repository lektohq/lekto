import { render } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import DocumentStateMarks from '#lib/components/DocumentStateMarks.svelte';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import { serverDay, ServerDay } from './server-day.svelte.ts';

// 11:00 UTC on 15 December: the 16th on Kiritimati, the 15th in Berlin and New York.
const MOMENT = new Date('2026-12-15T11:00:00Z');

describe('ServerDay', () => {
	it('counts today in the server’s zone, the browser’s only until that is known', () => {
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		const day = new ServerDay();
		expect(day.today(MOMENT)).toBe('2026-12-16');
		day.set('Europe/Berlin');
		expect(day.today(MOMENT)).toBe('2026-12-15');
	});

	it('loads the zone of the rules by date once', async () => {
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		const api = fakeApi({
			'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'America/New_York' })
		});
		vi.stubGlobal('fetch', api);
		const day = new ServerDay();
		await Promise.all([day.load(), day.load()]);
		await day.load();
		expect(calls(api)).toEqual(['GET /api/v1/rules/dates']);
		expect(day.zone).toBe('America/New_York');
		expect(day.today(MOMENT)).toBe('2026-12-15');
	});

	it('keeps the browser’s zone where it cannot load the server’s, and asks again later', async () => {
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		const api = fakeApi({ 'GET /api/v1/rules/dates': () => problem(503) });
		vi.stubGlobal('fetch', api);
		const day = new ServerDay();
		await day.load();
		expect(day.today(MOMENT)).toBe('2026-12-16');
		await day.load();
		expect(calls(api)).toHaveLength(2);
	});

	it('keeps the browser’s zone where it does not know the one the server names, and says so once', async () => {
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const api = fakeApi({
			'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'Factory' })
		});
		vi.stubGlobal('fetch', api);
		const day = new ServerDay();
		await day.load();
		expect(day.zone).toBeNull();
		expect(day.today(MOMENT)).toBe('2026-12-16');
		day.set('localtime');
		expect(day.today(MOMENT)).toBe('2026-12-16');
		expect(warn).toHaveBeenCalledTimes(1);
		warn.mockRestore();
	});

	it('draws the marks of a document kept until a day when the server’s zone is unknown', () => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		serverDay.set('Factory');
		try {
			expect(() =>
				render(DocumentStateMarks, {
					document: {
						resubmission: null,
						retention: {
							until: '2036-12-31',
							kept_for_good: false,
							origin: 'document_type',
							source_id: 't',
							set_by: null,
							set_at: null
						},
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
