/**
 * What the app and its service worker say to each other: the messages, and asking for an answer
 * within a time. Both sides use it, neither with the framework.
 */

export type WorkerMessage =
	/** To a window: go to `url` (`app-open.ts`). */
	| { type: 'open'; url: string }
	/** To a worker: which version it holds (answered with a `VersionAnswer`), take over now, keep
	 * these files (`app-update.ts`). */
	| { type: 'version' }
	| { type: 'skip-waiting' }
	| { type: 'keep'; urls: string[] };

export interface VersionAnswer {
	version: string;
}

/** What of a window or a worker is needed to talk to it. */
export interface Listener {
	postMessage(message: unknown, transfer: Transferable[]): void;
}

/** How long to wait for an answer. */
const ANSWER_WITHIN_MS = 1000;

export function tell(listener: Listener, message: WorkerMessage): void {
	listener.postMessage(message, []);
}

/** What `listener` answers to `message`; null where it says nothing in time, or is gone. */
export function ask<Answer>(
	listener: Listener,
	message: WorkerMessage,
	within: number = ANSWER_WITHIN_MS
): Promise<Answer | null> {
	return new Promise((resolve) => {
		const channel = new MessageChannel();
		const timer = setTimeout(() => done(null), within);
		function done(answer: Answer | null) {
			clearTimeout(timer);
			channel.port1.close();
			resolve(answer);
		}
		channel.port1.onmessage = (event: MessageEvent<Answer>) => done(event.data);
		try {
			listener.postMessage(message, [channel.port2]);
		} catch {
			done(null);
		}
	});
}

/** The message in `data`, what it carries still unchecked: it may come from another version. */
export function messageIn(data: unknown): { type?: WorkerMessage['type']; [key: string]: unknown } {
	return typeof data === 'object' && data !== null ? { ...data } : {};
}
