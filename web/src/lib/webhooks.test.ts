import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import { fakeApi } from '#lib/testing/api.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { deliveryOf } from '#lib/testing/system.ts';
import { reasonText } from '#lib/reasons.ts';
import { WEBHOOK_EVENT_TYPES } from '#lib/events.svelte.ts';
import type { Reason } from '#lib/reasons.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	EVENT_LABELS,
	eventLabel,
	sendTest,
	selectionVolume,
	failingText,
	switchedOffFailing,
	volumeLevel,
	volumeText
} from './webhooks.ts';

describe('how often webhook events come for one document', () => {
	it('says it in words and as a level for every event', () => {
		expect(volumeText('document.filed')).toBe(m.webhook_volume_times({ count: 1 }));
		expect(volumeText('document.node_started')).toBe(m.webhook_volume_run({ count: 13 }));
		expect(volumeText('document.lane_changed')).toBe(m.webhook_volume_range({ least: 2, most: 7 }));
		expect(volumeText('document.deleted')).toBe(m.webhook_volume_at_most_once());
		expect(volumeText('document.moved')).toBe(m.webhook_volume_rare());
		expect(WEBHOOK_EVENT_TYPES.map(volumeLevel)).toContain(3);
		expect([volumeLevel('document.filed'), volumeLevel('document.updated')]).toEqual([1, 2]);
		expect(volumeLevel('document.lane_changed')).toBe(2);
		expect(volumeLevel('document.node_completed')).toBe(3);
	});

	it('adds up the chosen events, and tells how many come from the steps', () => {
		expect(selectionVolume(['document.filed'], false)).toEqual({
			least: 1,
			most: 1,
			steps: { least: 0, most: 0 }
		});
		const all = selectionVolume([], true);
		expect(all).toEqual({ least: 31, most: 82, steps: { least: 26, most: 54 } });
		expect(selectionVolume([...WEBHOOK_EVENT_TYPES], false)).toEqual(all);
	});

	it('names every event by its own text', () => {
		const texts = WEBHOOK_EVENT_TYPES.map((type) => {
			const key = type.replace('document.', 'event_');
			return [type, m[key as keyof typeof m]];
		});
		expect(EVENT_LABELS).toStrictEqual(Object.fromEntries(texts));
	});

	it('names the logged events, an unknown one as it is', () => {
		expect(eventLabel('document.filed')).toBe(m.event_filed());
		expect(eventLabel('webhook.test')).toBe(m.event_test());
		expect(eventLabel('rule.send')).toBe(m.event_rule_send());
		expect(eventLabel('rule.ask')).toBe(m.event_rule_ask());
		expect(eventLabel('external.propose')).toBe(m.webhook_model_call_propose());
		expect(eventLabel('external.extract')).toBe(m.webhook_model_call_extract());
		expect(eventLabel('something.new')).toBe('something.new');
	});
});

describe('a webhook switched off', () => {
	it('was switched off by Lekto when its reason says so, not by a person', () => {
		const failing: Reason = { code: 'webhook_failing', params: {} };
		expect(switchedOffFailing({ disabled_reason: failing })).toBe(true);
		expect(switchedOffFailing({ disabled_reason: null })).toBe(false);
		const another: Reason = { code: 'text', params: { text: 'Paused' } };
		expect(switchedOffFailing({ disabled_reason: another })).toBe(false);
		expect(failingText(1)).toBe(m.webhook_failing_one());
		expect(failingText(12)).toBe(m.webhook_failing({ count: '12' }));
	});
});

describe('a test request', () => {
	it('says why Lekto did not send it in the words of the UI, as the log does', async () => {
		const reason = reasonOf('delivery_secret_unusable');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/webhooks/hook/test': () =>
					deliveryOf({
						event_type: 'webhook.test',
						document_id: null,
						document: null,
						outcome: 'dropped',
						status_code: null,
						error: 'the secret cannot be read',
						reason
					})
			})
		);
		const said = vi.spyOn(toast, 'error');
		await sendTest('hook');
		expect(said).toHaveBeenCalledWith(m.webhook_test_failed({ reason: reasonText(reason) }));
		said.mockRestore();
	});

	it('succeeds only where the receiver took it', async () => {
		const [done, failed] = [vi.spyOn(toast, 'success'), vi.spyOn(toast, 'error')];
		let answer = deliveryOf({ outcome: 'delivered', status_code: 204, error: null, reason: null });
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/webhooks/hook/test': () => answer }));
		await sendTest('hook');
		expect(done).toHaveBeenCalledExactlyOnceWith(m.webhook_test_ok({ status: 204 }));
		expect(failed).not.toHaveBeenCalled();
		answer = deliveryOf({ outcome: 'gave_up', status_code: 500, error: null, reason: null });
		await sendTest('hook');
		expect(failed).toHaveBeenCalledExactlyOnceWith(m.webhook_test_failed({ reason: '500' }));
		expect(done).toHaveBeenCalledOnce();
	});
});
