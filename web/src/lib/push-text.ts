import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';

/**
 * The words of a notification (web/DESIGN.md, "App"). The server sends data only (its kind and
 * parameters, `services.push`); the service worker words it here in the device's language, the
 * one the web UI spoke when the device subscribed.
 *
 * Why it is built so: `.knowledge/references/2026-11-06-ios-web-apps.md`.
 */
export interface PushPayload {
	kind: string;
	params: Record<string, unknown>;
	url: string;
	badge: number | null;
	tag: string | null;
	locale: string;
}

/** The data of a push (`event.data`), or the test notification's words where it has none or
 * none that is JSON. */
export function pushPayload(data: { json(): unknown } | null, base: string): PushPayload {
	try {
		const payload = data?.json();
		if (payload && typeof payload === 'object') return payload as PushPayload;
	} catch {
		// no JSON: the test notification below
	}
	return { kind: 'test', params: {}, url: `${base}/`, badge: null, tag: null, locale: 'en' };
}

export interface PushText {
	title: string;
	body: string;
}

type Locale = 'de' | 'en';

function text(value: unknown): string {
	return typeof value === 'string' ? value : '';
}

function count(value: unknown): number {
	return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

export function pushText(payload: PushPayload): PushText {
	const options = { locale: (payload.locale === 'de' ? 'de' : 'en') as Locale };
	const params = payload.params ?? {};
	switch (payload.kind) {
		case 'waiting': {
			const waiting = Math.max(1, count(params.count));
			const fresh = count(params.new);
			const titles = Array.isArray(params.titles) ? params.titles.map(text).filter(Boolean) : [];
			const title =
				waiting === 1
					? m.push_waiting_one({}, options)
					: m.push_waiting_many({ count: formatNumber(waiting) }, options);
			const body = titles.length
				? titles.join(' · ')
				: fresh > 1
					? m.push_waiting_new({ count: formatNumber(fresh) }, options)
					: '';
			return { title, body };
		}
		case 'webhook_disabled':
			return {
				title: m.push_webhook_disabled_title({ name: text(params.name) }, options),
				body: m.push_webhook_disabled_body({}, options)
			};
		case 'mailbox_failed':
			return {
				title: m.push_mailbox_failed_title({ name: text(params.name) }, options),
				body: m.push_mailbox_failed_body({}, options)
			};
		case 'folder_failed':
			return {
				title: m.push_folder_failed_title({ name: text(params.name) }, options),
				body: text(params.file)
					? m.push_folder_file_failed_body({ file: text(params.file) }, options)
					: m.push_folder_failed_body({}, options)
			};
		case 'rule': {
			// One document: the title and text the rule wrote; several: counted, with titles.
			const documents = Math.max(1, count(params.count));
			const rule = text(params.rule);
			if (documents === 1 && text(params.title))
				return { title: text(params.title), body: text(params.text) };
			if (documents === 1) return { title: m.push_rule_one({}, options), body: '' };
			const titles = Array.isArray(params.titles) ? params.titles.map(text).filter(Boolean) : [];
			return {
				title: rule
					? m.push_rule_named({ rule, count: formatNumber(documents) }, options)
					: m.push_rule_several({ count: formatNumber(documents) }, options),
				body: titles.join(' · ')
			};
		}
		case 'job_failed':
			return {
				title: m.push_job_failed_title({}, options),
				body: m.push_job_failed_body({}, options)
			};
		case 'proposals': {
			// A new proposal: its kind and name, who proposed it, and for how many documents by now.
			const KIND: Record<string, (inputs: object, options: { locale: Locale }) => string> = {
				contact: m.proposal_kind_contact,
				document_type: m.proposal_kind_document_type,
				tag: m.proposal_kind_tag
			};
			const kind = Object.hasOwn(KIND, text(params.proposal_kind))
				? KIND[text(params.proposal_kind)]({}, options)
				: '';
			const documents = Math.max(1, count(params.documents));
			const name = text(params.name);
			const by = text(params.by);
			const counted = formatNumber(documents);
			// Without the documents' titles on a locked screen: neither the name nor who proposed it.
			return {
				title: name
					? m.push_proposal_title({ kind, name }, options)
					: m.push_proposal_title_unnamed({ kind }, options),
				body: by
					? documents === 1
						? m.push_proposal_body_one({ by }, options)
						: m.push_proposal_body({ by, count: counted }, options)
					: documents === 1
						? m.push_proposal_body_unnamed_one({}, options)
						: m.push_proposal_body_unnamed({ count: counted }, options)
			};
		}
		default:
			return { title: m.push_test_title({}, options), body: m.push_test_body({}, options) };
	}
}
