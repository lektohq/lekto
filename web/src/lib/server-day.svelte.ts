/**
 * Today as the core counts it: the day in the server's time zone (`TZ`, which
 * `GET /rules/dates` names). In it a resubmission falls due, a retention date expires and a day
 * before today is refused (docs/use/documents.md, "Resubmission and retention"); the web UI takes
 * today for them from here and nowhere else (`tests/design-system.test.ts`). Loaded once after
 * signing in; until then, and where it cannot be read, the browser's zone counts.
 */
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import { isoDayIn } from '#lib/dates.ts';
import { browserZone } from '#lib/i18n.ts';

export class ServerDay {
	/** The server's time zone; null until it is known. */
	zone = $state<string | null>(null);
	#loading: Promise<void> | null = null;

	/** Loads the zone once; a failure keeps the browser's, and is tried again at the next call. */
	load(): Promise<void> {
		this.#loading ??= unwrap(api.GET('/api/v1/rules/dates')).then(
			(found) => {
				this.zone = found.time_zone;
			},
			() => {
				this.#loading = null;
			}
		);
		return this.#loading;
	}

	/** The zone as given (the tests'), without asking the API. */
	set(zone: string | null): void {
		this.zone = zone;
		this.#loading = Promise.resolve();
	}

	/** Today as an ISO day, in the server's zone (the browser's until it is known). */
	today(now: Date | number = Date.now()): string {
		return isoDayIn(now, this.zone ?? browserZone());
	}
}

export const serverDay = new ServerDay();
