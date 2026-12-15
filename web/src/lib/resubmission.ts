/**
 * A document's resubmission and its retention date (docs/use/documents.md, "Resubmission and
 * retention"): the day its editors want to look at it again, picked as tomorrow, in a week, in
 * a month or as a day of one's own, due from that day on; the day it is kept until, with where
 * it comes from.
 */
import type { components } from '#lib/api/schema.ts';
import { BASE } from '#lib/base.ts';
import { isoDayLocal, lastDayOfMonth } from '#lib/dates.ts';
import { formatDate } from '#lib/i18n.ts';
import { userName, type Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';

export type Resubmission = components['schemas']['ResubmissionOut'];
export type ResubmissionState = components['schemas']['ResubmissionState'];
export type Retention = components['schemas']['RetentionOut'];
export type RetentionState = components['schemas']['RetentionState'];
export type RetentionOrigin = components['schemas']['RetentionOrigin'];
export type Hidden = components['schemas']['HiddenOut'];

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

/** The day of a quick pick as of `today` (ISO, in the browser's time): tomorrow, in seven days,
 * on the same day of the next month (its last day where that month is shorter). */
export function presetDay(preset: Exclude<Preset, 'date'>, today: Date): string {
	const year = today.getFullYear();
	const month = today.getMonth();
	const day = today.getDate();
	if (preset === 'tomorrow') return isoDayLocal(new Date(year, month, day + 1));
	if (preset === 'week') return isoDayLocal(new Date(year, month, day + 7));
	const next = new Date(year, month + 1, 1);
	const last = lastDayOfMonth(next.getFullYear(), next.getMonth() + 1);
	return isoDayLocal(new Date(next.getFullYear(), next.getMonth(), Math.min(day, last)));
}

/** A day with its weekday: "Mo., 21.12.2026". */
export function weekdayDate(day: string): string {
	return formatDate(day, { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });
}

/** The rule editor filled in for a resubmission of a document in `space` (its rule there):
 * nothing is saved until one saves it. */
export function resubmissionRuleHref(space: string | null): string {
	const params = new URLSearchParams({ for: 'resubmission' });
	if (space) params.set('space', space);
	return `${BASE}/rules/new?${params}`;
}

/** Whether the resubmission's day has come (today or before). */
export function isDue(resubmission: Resubmission | null | undefined, today: Date): boolean {
	return Boolean(resubmission && resubmission.day <= isoDayLocal(today));
}

/** Whether the document is kept until today or before: its time is up. */
export function isExpired(retention: Retention | null | undefined, today: Date): boolean {
	return Boolean(retention?.until && retention.until <= isoDayLocal(today));
}

/** Who set the resubmission and when: "gesetzt von Erika am 14.12.2026", "von einer Regel". */
export function resubmissionBy(resubmission: Resubmission, lookup: Lookup | null): string {
	const date = formatDate(resubmission.set_at);
	if (resubmission.rule_id) return m.resubmission_by_rule({ date });
	if (!resubmission.set_by) return m.resubmission_by_gone({ date });
	return m.resubmission_by({ name: userName(lookup?.users ?? [], resubmission.set_by), date });
}

/** A period's source by its kind and name: "Typ Rechnung", "Tag Steuer". */
export function sourceName(
	origin: RetentionOrigin,
	id: string | null,
	lookup: Lookup | null
): string {
	const named = (list: readonly { id: string; name: string }[]) =>
		list.find((entry) => entry.id === id)?.name ?? m.rule_unknown();
	switch (origin) {
		case 'document_type':
			return m.retention_source_type({ name: named(lookup?.documentTypes ?? []) });
		case 'document_type_group':
			return m.retention_source_group({ name: named(lookup?.tags ?? []) });
		case 'tag':
			return m.retention_source_tag({ name: named(lookup?.tags ?? []) });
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
