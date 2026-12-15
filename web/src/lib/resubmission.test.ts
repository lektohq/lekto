import { describe, expect, it } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { lookupOf } from '#lib/testing/master-data.ts';
import {
	isDue,
	isExpired,
	presetDay,
	resubmissionBy,
	resubmissionRuleHref,
	retentionDay,
	retentionOrigin,
	type Resubmission,
	type Retention
} from './resubmission.ts';

const resubmission: Resubmission = {
	day: '2026-12-15',
	note: '',
	set_at: '2026-12-01T09:00:00Z',
	set_by: 'erika',
	rule_id: null
};

const retention: Retention = {
	until: '2036-12-31',
	kept_for_good: false,
	origin: 'document_type',
	source_id: 'invoice',
	set_by: null,
	set_at: null
};

const lookup = lookupOf({
	documentTypes: [{ id: 'invoice', name: 'Rechnung' }],
	users: [{ id: 'erika', display_name: 'Erika' }]
});

describe('presetDay', () => {
	const today = new Date(2026, 0, 31);

	it('picks tomorrow and a week ahead', () => {
		expect(presetDay('tomorrow', today)).toBe('2026-02-01');
		expect(presetDay('week', today)).toBe('2026-02-07');
	});

	it('picks the same day of the next month, its last day where that month is shorter', () => {
		expect(presetDay('month', today)).toBe('2026-02-28');
		expect(presetDay('month', new Date(2026, 11, 15))).toBe('2027-01-15');
	});
});

describe('isDue and isExpired', () => {
	const today = new Date(2026, 11, 15);

	it('takes a resubmission as due from its day on', () => {
		expect(isDue(resubmission, today)).toBe(true);
		expect(isDue({ ...resubmission, day: '2026-12-14' }, today)).toBe(true);
		expect(isDue({ ...resubmission, day: '2026-12-16' }, today)).toBe(false);
		expect(isDue(null, today)).toBe(false);
	});

	it('takes a document as expired once it is kept until today or before, never when for good', () => {
		expect(isExpired({ ...retention, until: '2026-12-15' }, today)).toBe(true);
		expect(isExpired({ ...retention, until: '2026-12-16' }, today)).toBe(false);
		expect(isExpired({ ...retention, until: null, kept_for_good: true }, today)).toBe(false);
		expect(isExpired(null, today)).toBe(false);
	});
});

describe('who set it and where it comes from', () => {
	it('names the person, a rule, or one who is gone', () => {
		const date = formatDate(resubmission.set_at);
		expect(resubmissionBy(resubmission, lookup)).toBe(m.resubmission_by({ name: 'Erika', date }));
		expect(resubmissionBy({ ...resubmission, set_by: null, rule_id: 'r' }, lookup)).toBe(
			m.resubmission_by_rule({ date })
		);
		expect(resubmissionBy({ ...resubmission, set_by: null }, lookup)).toBe(
			m.resubmission_by_gone({ date })
		);
	});

	it('names the period a retention date comes from, or who set it by hand', () => {
		expect(retentionOrigin(retention, lookup)).toBe(
			m.retention_from({ source: m.retention_source_type({ name: 'Rechnung' }) })
		);
		const manual: Retention = {
			...retention,
			origin: 'manual',
			source_id: null,
			set_by: 'erika',
			set_at: '2026-12-14T10:00:00Z'
		};
		expect(retentionOrigin(manual, lookup)).toBe(
			m.retention_by({ name: 'Erika', date: formatDate('2026-12-14T10:00:00Z') })
		);
	});

	it('words kept for good as such', () => {
		expect(retentionDay(retention)).toBe(formatDate('2036-12-31'));
		expect(retentionDay({ until: null, kept_for_good: true })).toBe(m.retention_for_good());
	});
});

describe('resubmissionRuleHref', () => {
	it('opens the rule editor filled in for a resubmission, in the document’s space', () => {
		expect(resubmissionRuleHref('home')).toMatch(/\/rules\/new\?for=resubmission&space=home$/);
		expect(resubmissionRuleHref(null)).toMatch(/\/rules\/new\?for=resubmission$/);
	});
});
