import { describe, expect, it, vi } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { validate } from '#lib/rules/model.ts';
import { resubmissionOf, retentionOf } from '#lib/testing/documents.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import {
	isDue,
	isExpired,
	keepingOf,
	newPeriod,
	periodOf,
	periodShort,
	samePeriod,
	presetDay,
	sourceName,
	resubmissionBy,
	resubmissionRuleHref,
	resubmissionRuleModel,
	retentionDay,
	retentionOrigin,
	type Retention
} from './resubmission.ts';

const resubmission = resubmissionOf({
	day: '2026-12-15',
	set_at: '2026-12-01T09:00:00Z',
	set_by: 'erika'
});
const retention = retentionOf();

const lookup = lookupOf({
	documentTypes: [{ id: 'invoice', name: 'Rechnung' }],
	users: [{ id: 'erika', display_name: 'Erika' }]
});

describe('presetDay', () => {
	const today = '2026-01-31';

	it('picks tomorrow and a week ahead', () => {
		expect(presetDay('tomorrow', today)).toBe('2026-02-01');
		expect(presetDay('week', today)).toBe('2026-02-07');
	});

	it('picks the same day of the next month, its last day where that month is shorter', () => {
		expect(presetDay('month', today)).toBe('2026-02-28');
		expect(presetDay('month', '2026-12-15')).toBe('2027-01-15');
	});

	it('counts from the day it is given, whatever the zone of the browser', () => {
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		expect(presetDay('tomorrow', '2026-12-31')).toBe('2027-01-01');
		vi.stubEnv('TZ', 'Pacific/Pago_Pago');
		expect(presetDay('week', '2026-12-31')).toBe('2027-01-07');
	});
});

describe('isDue and isExpired', () => {
	const today = '2026-12-15';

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

	it('names a type group by its name, and the period of a tag by the tag', () => {
		const groups = lookupOf({
			documentTypes: [{ id: 'invoice', name: 'Rechnung' }],
			tags: [
				{ id: 'contracts', name: 'Verträge' },
				{ id: 'tax', name: 'Steuer' }
			]
		});
		expect(sourceName('document_type_group', 'contracts', groups)).toBe(
			m.retention_source_group({ name: 'Verträge' })
		);
		expect(sourceName('tag', 'tax', groups)).toBe(m.retention_source_tag({ name: 'Steuer' }));
	});

	it('names a type, type group or tag deleted since as such, an unknown one while nothing loaded', () => {
		const deleted = m.retention_source_deleted();
		expect(retentionOrigin({ ...retention, source_id: 'gone' }, lookup)).toBe(
			m.retention_from({ source: m.retention_source_type({ name: deleted }) })
		);
		expect(sourceName('document_type_group', 'gone', lookup)).toBe(
			m.retention_source_group({ name: deleted })
		);
		expect(sourceName('tag', 'gone', lookup)).toBe(m.retention_source_tag({ name: deleted }));
		expect(sourceName('document_type', 'invoice', null)).toBe(
			m.retention_source_type({ name: m.rule_unknown() })
		);
	});

	it('names one who set a date by hand and is gone as such', () => {
		const gone: Retention = {
			...retention,
			origin: 'manual',
			source_id: null,
			set_by: null,
			set_at: '2026-12-14T10:00:00Z'
		};
		expect(retentionOrigin(gone, lookup)).toBe(
			m.retention_by_gone({ date: formatDate('2026-12-14T10:00:00Z') })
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

describe('a retention period', () => {
	const tenYears = {
		base: 'document_date' as const,
		field_id: null,
		bound: null,
		shift: { count: 10, unit: 'years' as const },
		end_of: 'year' as const
	};

	it('reads none, a period and never, and writes them as the API takes them', () => {
		expect(keepingOf(null)).toEqual({ keeping: 'none', date: newPeriod() });
		expect(keepingOf({ never: true }).keeping).toBe('never');
		const { keeping, date } = keepingOf(tenYears);
		expect(keeping).toBe('period');
		expect(periodOf(keeping, date)).toEqual(tenYears);
		expect(periodOf('never', date)).toEqual({ never: true });
		expect(periodOf('none', date)).toBeNull();
	});

	it('is the same however the API ordered it', () => {
		const { end_of, ...rest } = tenYears;
		expect(samePeriod({ end_of, ...rest }, tenYears)).toBe(true);
		expect(samePeriod(null, undefined)).toBe(true);
		expect(samePeriod(tenYears, { ...tenYears, end_of: null })).toBe(false);
		expect(samePeriod({ never: true }, null)).toBe(false);
	});

	it('says in short how long it keeps', () => {
		expect(periodShort(tenYears, null)).toBe(m.rule_date_years({ count: '10' }));
		expect(periodShort({ never: true }, null)).toBe(m.retention_for_good());
		const onField = { ...tenYears, base: 'field' as const, field_id: 'due', shift: null };
		expect(periodShort(onField, null)).toBe(m.retention_mode_period());
		// On a date of its own, without fields known: that date by name.
		expect(periodShort({ ...tenYears, shift: null }, null)).toBe(m.rule_date_base_document_date());
		// Before a date: how long, as after one.
		const before = { ...tenYears, shift: { count: -2, unit: 'years' as const } };
		expect(periodShort(before, null)).toBe(m.rule_date_years({ count: '2' }));
	});
});

describe('resubmissionRuleModel', () => {
	it('puts the document up for review on the day of its resubmission, its note as the reason', () => {
		const model = resubmissionRuleModel();
		expect(model.name).toBe(m.rule_field_resubmission());
		expect(model.triggers).toEqual(['date']);
		expect(model.date).toMatchObject({ base: 'resubmission', direction: 'on' });
		expect(model.actions).toHaveLength(1);
		const [review] = model.actions;
		expect(review.type === 'force_review' && review.reason).toBe(
			`{{ resubmission_note | default: '${m.rule_field_resubmission()}' }}`
		);
	});

	it('can be saved as it is: it holds for every document with a resubmission', () => {
		const model = resubmissionRuleModel();
		expect(validate(model, [])).toEqual({});
		expect(model.conditions.items).toMatchObject([
			{ field: 'resubmission', op: 'present', value: null }
		]);
	});
});
