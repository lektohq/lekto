/** A fake of the browser's event stream for tests, and the app's stream started on it. */
import { events } from '#lib/events.svelte.ts';

type Listener = (message: { data: string }) => void;

/** What the app opens as its `EventSource`: the listeners it adds, the messages sent to them. */
export class FakeEventSource {
	/** The source opened last. */
	static last: FakeEventSource;
	onopen: (() => void) | null = null;
	onerror: (() => void) | null = null;
	readyState = 1;
	closed = false;
	readonly #listeners = new Map<string, Listener[]>();

	constructor(readonly url: string) {
		FakeEventSource.last = this;
	}

	/** The types the app listens for. */
	get types(): string[] {
		return [...this.#listeners.keys()];
	}

	addEventListener(type: string, listener: Listener) {
		this.#listeners.set(type, [...(this.#listeners.get(type) ?? []), listener]);
	}

	close() {
		this.closed = true;
		this.readyState = 2;
	}

	/** An event of `type` with `data`, as the API writes it. */
	send(type: string, data: object = {}) {
		this.message(type, JSON.stringify({ type, id: crypto.randomUUID(), occurred_at: '', ...data }));
	}

	/** A message of `type` with the text `data`: nothing once the stream is closed, and an error
	 * where the app listens for no such type, a slip in the test. */
	message(type: string, data: string) {
		const listeners = this.#listeners.get(type);
		if (!listeners) throw new Error(`nobody listens for ${type}`);
		if (this.closed) return;
		for (const listener of listeners) listener({ data });
	}
}

/** Starts the app's event stream on a fake; the function sends an event to it. A test stops it
 * with `events.stop()`. */
export function streamEvents(): (type: string, data?: object) => void {
	events.useFactory((url) => new FakeEventSource(url) as unknown as EventSource);
	events.start(() => {});
	return (type, data = {}) => FakeEventSource.last.send(type, data);
}
