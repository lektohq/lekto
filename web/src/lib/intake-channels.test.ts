import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { userOf } from '#lib/testing/master-data.ts';
import {
	fallbackBody,
	fallbackChoice,
	fallbackOptions,
	intervalLabel,
	intervalOptions,
	NOTHING,
	outcomeCount,
	takesForOther,
	toneOf
} from './intake-channels.ts';

describe('an intake channel', () => {
	it('says how often it looks', () => {
		expect(intervalLabel(1)).toBe(m.mail_interval_minute());
		expect(intervalLabel(15)).toBe(m.mail_interval_minutes({ count: 15 }));
		expect(intervalLabel(60)).toBe(m.mail_interval_hour());
		expect(intervalLabel(180)).toBe(m.mail_interval_hours({ count: 3 }));
		expect(intervalLabel(1440)).toBe(m.mail_interval_day());
		expect(intervalOptions(7).map((option) => option.value)).toEqual([
			'1',
			'5',
			'7',
			'15',
			'30',
			'60',
			'180',
			'720',
			'1440'
		]);
	});

	it('tells the state of its runs: failing, working, not run yet', () => {
		const error = { code: 'folder_missing' as const, params: {} };
		expect(toneOf({ error, last_success_at: '2026-12-01T08:00:00Z' })).toBe('red');
		expect(toneOf({ error: null, last_success_at: '2026-12-01T08:00:00Z' })).toBe('green');
		expect(toneOf({ error: null, last_success_at: null })).toBe('muted');
	});

	it('takes nothing without a rule, or everything for one active person', () => {
		expect(fallbackChoice(null)).toBe(NOTHING);
		expect(fallbackChoice({ fallback: 'everything', fallback_user_id: 'u1' })).toBe('u1');
		expect(fallbackChoice({ fallback: 'nothing', fallback_user_id: null })).toBe(NOTHING);
		expect(fallbackBody('u1')).toEqual({ fallback: 'everything', fallback_user_id: 'u1' });
		expect(fallbackBody(NOTHING)).toEqual({ fallback: 'nothing', fallback_user_id: null });
		const users = [
			userOf({ id: 'u1', username: 'erika', active: true }),
			userOf({ id: 'u2', username: 'max', active: false })
		];
		expect(fallbackOptions(users, NOTHING).map((option) => option.value)).toEqual([NOTHING, 'u1']);
		expect(fallbackOptions(users, 'u2').map((option) => option.value)).toEqual([
			NOTHING,
			'u1',
			'u2'
		]);
	});

	it('offers who is no admin themselves alone, and leaves another person to an admin', () => {
		const users = [
			userOf({ id: 'u1', username: 'erika', active: true }),
			userOf({ id: 'u2', username: 'max', active: true }),
			userOf({ id: 'u3', username: 'jane', active: true })
		];
		expect(fallbackOptions(users, NOTHING, 'u1').map((option) => option.value)).toEqual([
			NOTHING,
			'u1'
		]);
		expect(fallbackOptions(users, 'u2', 'u1').map((option) => option.value)).toEqual([
			NOTHING,
			'u1',
			'u2'
		]);
		expect(takesForOther('u2', 'u1')).toBe(true);
		expect(takesForOther('u1', 'u1')).toBe(false);
		expect(takesForOther(NOTHING, 'u1')).toBe(false);
		expect(takesForOther('', 'u1')).toBe(false);
	});

	it('counts a log by outcome, all of them without a choice', () => {
		const counts = { taken: 3, skipped: 2, failed: 1 };
		expect(outcomeCount(counts, undefined)).toBe(6);
		expect(outcomeCount(counts, ['taken', 'failed'])).toBe(4);
	});
});
