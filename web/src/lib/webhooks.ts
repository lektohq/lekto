// What the webhook pages share: sending a test delivery and telling how it went, and the names
// of the events a webhook reports or logs.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
import { toast } from 'svelte-sonner';
import { formatNumber } from '#lib/i18n.ts';
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import { reportError } from '#lib/errors.ts';
import { WEBHOOK_EVENT_TYPES, type WebhookEventType } from '#lib/events.svelte.ts';
import { MODEL_CALL_LABELS } from '#lib/model-calls.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText } from '#lib/reasons.ts';
import type { components } from '#lib/api/schema.ts';
import { own } from '#lib/utils.ts';

/** What the API takes of a webhook (`tests/api-limits.test.ts` holds them to `openapi.json`). */
export const WEBHOOK_LIMITS = {
	name: 100,
	url: 2000,
	body: 10_000,
	headers: 20,
	headerName: 100,
	headerValue: 4096,
	openTasks: { min: 1, max: 64, default: 4 }
} as const;

/** What a webhook sends as its body. */
export const BODY_LABELS: Record<components['schemas']['BodyFormat'], () => string> = {
	thin: m.webhook_body_thin,
	full: m.webhook_body_full,
	template: m.webhook_body_template
};

/** Send a test event through the webhook; the outcome is a toast. */
export async function sendTest(id: string): Promise<void> {
	try {
		const delivery = await unwrap(
			api.POST('/api/v1/webhooks/{id}/test', { params: { path: { id } } })
		);
		if (delivery.outcome === 'delivered')
			toast.success(m.webhook_test_ok({ status: delivery.status_code ?? 0 }));
		else
			// Why Lekto did not send it in the words of the UI, as the log says it; else the
			// answer's error or status.
			toast.error(
				m.webhook_test_failed({
					reason: delivery.reason
						? reasonText(delivery.reason)
						: (delivery.error ?? String(delivery.status_code ?? ''))
				})
			);
	} catch (error) {
		reportError(error);
	}
}

/** The events a webhook may report, by name. */
export const EVENT_LABELS: Record<WebhookEventType, () => string> = {
	'document.received': m.event_received,
	'document.node_started': m.event_node_started,
	'document.node_deferred': m.event_node_deferred,
	'document.node_delegated': m.event_node_delegated,
	'document.node_completed': m.event_node_completed,
	'document.lane_changed': m.event_lane_changed,
	'document.filed': m.event_filed,
	'document.updated': m.event_updated,
	'document.trashed': m.event_trashed,
	'document.restored': m.event_restored,
	'document.hidden': m.event_hidden,
	'document.unhidden': m.event_unhidden,
	'document.deleted': m.event_deleted,
	'document.review_required': m.event_review_required,
	'document.confirmed': m.event_confirmed,
	'document.moved': m.event_moved,
	'document.date_reached': m.event_date_reached
};

// What else the log of a webhook holds: a test, a rule sending or asking, a model call.
const LOGGED_LABELS: Record<string, () => string> = {
	'webhook.test': m.event_test,
	'rule.send': m.event_rule_send,
	'rule.ask': m.event_rule_ask,
	'external.propose': MODEL_CALL_LABELS.propose,
	'external.extract': MODEL_CALL_LABELS.extract
};

/** The name of an event in the log of a webhook; an unknown one as it is. */
export function eventLabel(type: string): string {
	// Only the tables' own entries: `toString` is no event.
	const label = own<() => string>(EVENT_LABELS, type) ?? own(LOGGED_LABELS, type);
	return label ? label() : type;
}

/** How often an event typically comes for one document: at least and at most; `run` for the
 * steps, which come once in every processing run (13 steps; a document runs once or twice). */
interface Volume {
	least: number;
	most: number;
	run?: boolean;
}

const STEPS = 13;
export const EVENT_VOLUME: Record<WebhookEventType, Volume> = {
	'document.received': { least: 1, most: 1 },
	'document.node_started': { least: STEPS, most: 2 * STEPS, run: true },
	'document.node_deferred': { least: 0, most: 1 },
	'document.node_delegated': { least: 0, most: 1 },
	'document.node_completed': { least: STEPS, most: 2 * STEPS, run: true },
	'document.lane_changed': { least: 2, most: 7 },
	'document.filed': { least: 1, most: 1 },
	'document.updated': { least: 1, most: 5 },
	'document.trashed': { least: 0, most: 1 },
	'document.restored': { least: 0, most: 1 },
	'document.hidden': { least: 0, most: 1 },
	'document.unhidden': { least: 0, most: 1 },
	'document.deleted': { least: 0, most: 1 },
	'document.review_required': { least: 0, most: 3 },
	'document.confirmed': { least: 0, most: 2 },
	'document.moved': { least: 0, most: 1 },
	'document.date_reached': { least: 0, most: 3 }
};

/** How often an event comes for one document, in words: "1×", "2–7×", "≈ 13× per run". */
export function volumeText(type: WebhookEventType): string {
	const { least, most, run } = EVENT_VOLUME[type];
	if (run) return m.webhook_volume_run({ count: formatNumber(least) });
	if (least === most) return m.webhook_volume_times({ count: formatNumber(least) });
	if (most <= 1)
		return type === 'document.deleted' ? m.webhook_volume_at_most_once() : m.webhook_volume_rare();
	return m.webhook_volume_range({ least: formatNumber(least), most: formatNumber(most) });
}

/** How loud an event is for one document, for `VolumeMeter`: 1 at most once, 2 a few times,
 * 3 a dozen or more. */
export function volumeLevel(type: WebhookEventType): 1 | 2 | 3 {
	const { most } = EVENT_VOLUME[type];
	return most <= 1 ? 1 : most <= 7 ? 2 : 3;
}

/** How many deliveries `types` bring for one document, at least and at most, and how many of
 * them come from the steps; every event for `all`. */
export function selectionVolume(
	types: readonly string[],
	all: boolean
): { least: number; most: number; steps: { least: number; most: number } } {
	const chosen = WEBHOOK_EVENT_TYPES.filter((type) => all || types.includes(type));
	const total = { least: 0, most: 0, steps: { least: 0, most: 0 } };
	for (const type of chosen) {
		const { least, most } = EVENT_VOLUME[type];
		total.least += least;
		total.most += most;
		if (type.startsWith('document.node_')) {
			total.steps.least += least;
			total.steps.most += most;
		}
	}
	return total;
}

/** Whether Lekto switched the webhook off after repeated failed deliveries (a person who switched
 * it off gives no reason). */
export function switchedOffFailing(
	webhook: Pick<components['schemas']['WebhookOut'], 'disabled_reason'>
): boolean {
	return webhook.disabled_reason?.code === 'webhook_failing';
}

/** How many deliveries in a row failed until Lekto switched the webhook off. */
export function failingText(streak: number): string {
	return streak === 1
		? m.webhook_failing_one()
		: m.webhook_failing({ count: formatNumber(streak) });
}
