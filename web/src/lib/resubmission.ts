/**
 * A document's resubmission and its retention date (docs/use/documents.md, "Resubmission and
 * retention"): the day its editors want to look at it again, picked as tomorrow, in a week, in
 * a month or as a day of one's own, due from that day on; the day it is kept until, with where
 * it comes from.
 */
import { newRuleHref, type Params } from '#lib/addresses.ts';
import type { components } from '#lib/api/schema.ts';
import { isoDayUtc, lastDayOfMonth, utcDay } from '#lib/dates.ts';
import { formatDate } from '#lib/i18n.ts';
import { userName, type FieldDefinition, type Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { SHIFTS, dateBaseLabel, describeDate } from '#lib/rules/describe.ts';
import {
	dateFromApi,
	dateToApi,
	newAction,
	newCondition,
	newGroup,
	newModel,
	type DateNode,
	type RuleModel
} from '#lib/rules/model.ts';

export type Resubmission = components['schemas']['ResubmissionOut'];
export type ResubmissionState = components['schemas']['ResubmissionState'];
export type Retention = components['schemas']['RetentionOut'];
export type RetentionState = components['schemas']['RetentionState'];
export type RetentionOrigin = components['schemas']['RetentionOrigin'];
export type Hidden = components['schemas']['HiddenOut'];
/** A retention period at a type, a type group or a tag: from a date of the document, or never
 * (kept for good). */
export type Period =
	components['schemas']['DateTriggerSchema'] | components['schemas']['KeptForGood'];
/** What a period at a type, a type group or a tag is: none, a period, kept for good. */
export type Keeping = 'none' | 'period' | 'never';

/** The longest note (mirrors `MAX_NOTE` in `backend/src/lekto/core/domain/resubmission.py`). */
export const MAX_NOTE = 500;

/** The quick picks of the day, and a day of one's own. */
export type Preset = 'tomorrow' | 'week' | 'month' | 'date';
export const PRESETS: readonly Preset[] = ['tomorrow', 'week', 'month', 'date'];

export const PRESET_LABELS: Record<Preset, () => string> = {
	tomorrow: m.resubmit_tomorrow,
	week: m.resubmit_week,
	month: m.resubmit_month,
	date: m.resubmit_date
};

/** The day of a quick pick as of `today` (an ISO day, the server's: `serverDay`): tomorrow, in
 * seven days, on the same day of the next month (its last day where that month is shorter). */
export function presetDay(preset: Exclude<Preset, 'date'>, today: string): string {
	const start = utcDay(today);
	const year = start.getUTCFullYear();
	const month = start.getUTCMonth();
	const day = start.getUTCDate();
	if (preset === 'tomorrow') return isoDayUtc(Date.UTC(year, month, day + 1));
	if (preset === 'week') return isoDayUtc(Date.UTC(year, month, day + 7));
	const next = new Date(Date.UTC(year, month + 1, 1));
	const last = lastDayOfMonth(next.getUTCFullYear(), next.getUTCMonth() + 1);
	return isoDayUtc(Date.UTC(next.getUTCFullYear(), next.getUTCMonth(), Math.min(day, last)));
}

/** A day with its weekday: "Mo., 21.12.2026". */
export function weekdayDate(day: string): string {
	return formatDate(day, { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });
}

/** The rule editor filled in for a resubmission of a document in `space` (its rule there):
 * nothing is saved until one saves it. */
export function resubmissionRuleHref(space: string | null): string {
	return newRuleHref(null, { for: 'resubmission', ...(space && { space }) });
}

/** The space the rule editor is to fill in a resubmission's rule for ('' for none named), as
 * `resubmissionRuleHref` asked for it; null where it is asked for no such rule. */
export function resubmissionRuleSpace(params: Params): string | null {
	return params.get('for') === 'resubmission' ? (params.get('space') ?? '') : null;
}

/** The rule "Regel anlegen" fills in: on the day of the resubmission, for every document that has
 * one, a review with its note as the reason ("Wiedervorlage" without one). It can be saved so. */
export function resubmissionRuleModel(): RuleModel {
	const model = newModel();
	model.name = m.rule_field_resubmission();
	model.triggers = ['date'];
	model.date = { ...model.date, base: 'resubmission', direction: 'on' };
	model.conditions = newGroup('all', [
		{ ...newCondition('resubmission'), op: 'present', value: null }
	]);
	model.actions = [
		newAction('force_review', {
			reason: `{{ resubmission_note | default: '${m.rule_field_resubmission()}' }}`
		})
	];
	return model;
}

/** Whether the resubmission's day has come: `today` (an ISO day, the server's: `serverDay`) or
 * before. */
export function isDue(resubmission: Resubmission | null | undefined, today: string): boolean {
	return Boolean(resubmission && resubmission.day <= today);
}

/** Whether the document is kept until `today` (an ISO day, the server's: `serverDay`) or before:
 * its time is up. */
export function isExpired(retention: Retention | null | undefined, today: string): boolean {
	return Boolean(retention?.until && retention.until <= today);
}

/** Who set the resubmission and when: "gesetzt von Erika am 14.12.2026", "von einer Regel". */
export function resubmissionBy(resubmission: Resubmission, lookup: Lookup | null): string {
	const date = formatDate(resubmission.set_at);
	if (resubmission.rule_id) return m.resubmission_by_rule({ date });
	if (!resubmission.set_by) return m.resubmission_by_gone({ date });
	return m.resubmission_by({ name: userName(lookup?.users ?? [], resubmission.set_by), date });
}

/** A period's source by its kind and name: "Typ Rechnung", "Tag Steuer"; one the master data
 * no longer holds is deleted (a document not done keeps the date it had from it): "Typ
 * (gelöscht)". Unknown while the master data has not loaded. */
export function sourceName(
	origin: RetentionOrigin,
	id: string | null,
	lookup: Lookup | null
): string {
	const named = (list: readonly { id: string; name: string }[] | undefined) =>
		list === undefined
			? m.rule_unknown()
			: (list.find((entry) => entry.id === id)?.name ?? m.retention_source_deleted());
	switch (origin) {
		case 'document_type':
			return m.retention_source_type({ name: named(lookup?.documentTypes) });
		case 'document_type_group':
			return m.retention_source_group({ name: named(lookup?.tags) });
		case 'tag':
			return m.retention_source_tag({ name: named(lookup?.tags) });
		case 'manual':
			return m.retention_manual();
	}
}

/** Where the retention date comes from: "aus Typ Rechnung", "von Hand, Erika am 14.12.2026". */
export function retentionOrigin(retention: Retention, lookup: Lookup | null): string {
	if (retention.origin !== 'manual') {
		return m.retention_from({ source: sourceName(retention.origin, retention.source_id, lookup) });
	}
	const date = retention.set_at ? formatDate(retention.set_at) : '';
	if (!retention.set_by) return m.retention_by_gone({ date });
	return m.retention_by({ name: userName(lookup?.users ?? [], retention.set_by), date });
}

/** The day it is kept until, in words: a date, or "unbefristet". */
export function retentionDay(retention: Pick<Retention, 'until' | 'kept_for_good'>): string {
	return retention.kept_for_good || !retention.until
		? m.retention_for_good()
		: formatDate(retention.until);
}

/** A new period: ten years after the document date, to the end of the year. */
export function newPeriod(): DateNode {
	return {
		base: 'document_date',
		fieldId: null,
		bound: null,
		direction: 'after',
		count: 10,
		unit: 'years',
		endOf: 'year'
	};
}

/** What a period is, and its date block (a new one where it has none). */
export function keepingOf(period: Period | null | undefined): { keeping: Keeping; date: DateNode } {
	if (!period) return { keeping: 'none', date: newPeriod() };
	if ('never' in period) return { keeping: 'never', date: newPeriod() };
	return { keeping: 'period', date: dateFromApi(period) };
}

/** The period as the API takes it; null: none. */
export function periodOf(keeping: Keeping, date: DateNode): Period | null {
	if (keeping === 'none') return null;
	return keeping === 'never' ? { never: true } : dateToApi(date);
}

/** Whether two periods are the same, however the API wrote them. */
export function samePeriod(a: Period | null | undefined, b: Period | null | undefined): boolean {
	const { keeping, date } = keepingOf(a);
	const other = keepingOf(b);
	return (
		JSON.stringify(periodOf(keeping, date)) === JSON.stringify(periodOf(other.keeping, other.date))
	);
}

/** A period in short, as a list shows it: "10 Jahre", "unbefristet", "Kündbar bis" (without
 * `lookup` a field's period is "Frist"). */
export function periodShort(
	period: Period,
	lookup: { fields: readonly FieldDefinition[] } | null
): string {
	if ('never' in period) return m.retention_for_good();
	const date = dateFromApi(period);
	if (date.direction !== 'on') return SHIFTS[date.unit](date.count);
	// A field by name where the fields are known.
	return date.base === 'field' && !lookup ? m.retention_mode_period() : dateBaseLabel(date, lookup);
}

/** A period in full: "10 Jahre nach „Dokumentdatum“, zum Ende des Jahres", "unbefristet". */
export function periodLong(
	period: Period,
	lookup: { fields: readonly FieldDefinition[] } | null
): string {
	return 'never' in period ? m.retention_for_good() : describeDate(dateFromApi(period), lookup);
}
