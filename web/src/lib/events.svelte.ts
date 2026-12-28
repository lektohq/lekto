/**
 * One `EventSource` on `/api/v1/events` for the signed-in session. Events are thin; pages listen
 * for the types they care about and fetch the state afresh. There is no replay: after a
 * reconnect, and once a first stream opens late, `generation` grows and pages reload what they
 * show. The stream ends on sign-out.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
import { BASE_API } from '#lib/api/base.ts';
import type { components } from '#lib/api/schema.ts';
import { coalesced } from '#lib/coalesce.ts';
import { everyOf } from '#lib/every-of.ts';

/** The events about a document that change what is shown of it. A green document under review,
 * and its confirming, have an event of their own alone. */
export const DOCUMENT_EVENT_TYPES = [
	'document.received',
	'document.node_started',
	'document.node_deferred',
	'document.node_delegated',
	'document.node_completed',
	'document.lane_changed',
	'document.filed',
	'document.updated',
	'document.trashed',
	'document.restored',
	'document.hidden',
	'document.unhidden',
	'document.deleted',
	'document.review_required',
	'document.confirmed'
] as const;
export type DocumentEventType = (typeof DOCUMENT_EVENT_TYPES)[number];

/** The events a webhook chooses from. Two are for webhooks only, the web UI does not listen to
 * them: `document.moved` comes with `document.filed`, and a date that is today
 * (`document.date_reached`) changes nothing of the document. */
export type WebhookEventType = Exclude<
	components['schemas']['EventBody']['type'],
	// Sent by hand from a webhook's page, never chosen.
	'webhook.test'
>;
export const WEBHOOK_EVENT_TYPES = everyOf<WebhookEventType>()([
	...DOCUMENT_EVENT_TYPES,
	'document.moved',
	'document.date_reached'
]);

/** The events without a document: a new model of the classifier (every user), the end of a
 * fetch of a mailbox and of a run of an intake folder (who manages the intake: `mailbox_id`,
 * `folder_id`), a changed proposal (who may create its kind, and its proposers:
 * `proposal_id`, `proposal_kind`). */
export const SYSTEM_EVENT_TYPES = [
	'classifier.trained',
	'mailbox.fetched',
	'intake_folder.scanned',
	'proposal.changed'
] as const;
export type SystemEventType = (typeof SYSTEM_EVENT_TYPES)[number];

/** The events of the caller's own searches: the meaning of a query is ready (`query`). */
export const SEARCH_EVENT_TYPES = ['search.meaning_ready'] as const;
export type SearchEventType = (typeof SEARCH_EVENT_TYPES)[number];

/** Events about a node of the graph: how far processing is, not where a document stands. */
// eslint-disable-next-line svelte/prefer-svelte-reactivity -- never changes
export const NODE_EVENTS: ReadonlySet<DocumentEventType> = new Set<DocumentEventType>([
	'document.node_started',
	'document.node_deferred',
	'document.node_delegated',
	'document.node_completed'
]);

export interface DocumentEvent {
	type: DocumentEventType;
	id: string;
	occurred_at: string;
	document_id: string;
	[key: string]: unknown;
}

/** `classifier.trained`: `number` and `examples` of the new model; `search.meaning_ready`:
 * `query`. */
export interface AdminEvent {
	type: SystemEventType | SearchEventType;
	id: string;
	occurred_at: string;
	[key: string]: unknown;
}

type Handler = (event: DocumentEvent) => void;
type AdminHandler = (event: AdminEvent) => void;

class EventStream {
	/** Grows whenever a stream opens after a while without one: shown data may be stale. */
	generation = $state(0);
	connected = $state(false);
	#source: EventSource | null = null;
	#handlers = new Set<Handler>();
	#adminHandlers = new Set<{ type: SystemEventType | SearchEventType; handler: AdminHandler }>();
	// Whether events may have passed unheard by the time the stream opens: one was open before (a
	// network break, the server closed it, the tab was hidden), or the first comes late (it did
	// not open at once, the tab was hidden from the start). `stop()` forgets it: the first stream
	// of the next sign-in opens with its pages.
	#missed = false;
	#factory: (url: string) => EventSource = (url) => new EventSource(url);

	/** For tests. */
	useFactory(factory: (url: string) => EventSource): void {
		this.#factory = factory;
	}

	/** Listen to all document events; returns the function that stops listening. */
	subscribe(handler: Handler): () => void {
		this.#handlers.add(handler);
		return () => this.#handlers.delete(handler);
	}

	/** Listen to one of the events without a document (an admin's, a search's); returns the
	 * function that stops listening. */
	on(type: SystemEventType | SearchEventType, handler: AdminHandler): () => void {
		const entry = { type, handler };
		this.#adminHandlers.add(entry);
		return () => this.#adminHandlers.delete(entry);
	}

	/**
	 * Open the stream. `onClosed` is called when the browser gave up on it (the API answered with
	 * an error, e.g. 401 after the session ended); the caller decides whether to start again.
	 */
	start(onClosed: () => void): void {
		if (this.#source) return;
		const source = this.#factory(`${BASE_API}/events`);
		this.#source = source;
		source.onopen = () => {
			this.connected = true;
			if (this.#missed) this.generation++;
			this.#missed = true;
		};
		source.onerror = () => {
			this.connected = false;
			this.#missed = true;
			// Network breaks are retried by the browser itself; a closed source is not.
			if (source.readyState === 2) {
				this.#close();
				onClosed();
			}
		};
		for (const type of DOCUMENT_EVENT_TYPES) {
			source.addEventListener(type, (message) => {
				const event = parsed<DocumentEvent>(message);
				if (event) for (const handler of this.#handlers) handler(event);
			});
		}
		for (const type of [...SYSTEM_EVENT_TYPES, ...SEARCH_EVENT_TYPES]) {
			source.addEventListener(type, (message) => {
				const event = parsed<AdminEvent>(message);
				if (!event) return;
				for (const entry of this.#adminHandlers) if (entry.type === type) entry.handler(event);
			});
		}
	}

	/** Do without the stream for a while (the tab is hidden, `lib/visible.ts`), open or not yet:
	 * after the next `start` the pages read anew what they missed meanwhile. */
	pause(): void {
		this.#close();
		this.#missed = true;
	}

	/** Close the stream for good (sign-out): the next `start` opens a first stream again. */
	stop(): void {
		this.#close();
		this.#missed = false;
	}

	#close(): void {
		this.#source?.close();
		this.#source = null;
		this.connected = false;
	}
}

/** The event of a message; null for a malformed one. */
function parsed<T>(message: Event): T | null {
	try {
		return JSON.parse((message as MessageEvent<string>).data) as T;
	} catch {
		return null;
	}
}

export const events = new EventStream();

/** Run `run` after a node of the document `id` completed (`node`: that one alone), once for nodes
 * that complete side by side; returns the function that stops it. */
export function onNodesOf(id: string, run: () => void, node?: string): () => void {
	const later = coalesced(run);
	const stop = events.subscribe((event) => {
		if (event.document_id !== id || event.type !== 'document.node_completed') return;
		if (node === undefined || event.node === node) later();
	});
	return () => {
		stop();
		later.cancel();
	};
}
