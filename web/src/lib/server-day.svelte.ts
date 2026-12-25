/**
 * Today as the core counts it: the day in the server's time zone (`TZ`, which
 * `GET /rules/dates` names). In it a resubmission falls due, a retention date expires and a day
 * before today is refused (docs/use/documents.md, "Resubmission and retention"), and from it the
 * periods that move with the day are reckoned; the web UI takes today from here and nowhere else
 * (`tests/design-system.test.ts`). Loaded once after signing in; until then, where it cannot be
 * read, and where the browser does not know the zone it names (the core takes every name
 * `zoneinfo` opens, `Factory` and `localtime` too), the browser's zone counts.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { createSubscriber } from 'svelte/reactivity';
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import { isoDayIn } from '#lib/dates.ts';
import { browserZone } from '#lib/i18n.ts';
import { pollWhileVisible } from '#lib/visible.ts';

/** How often a tab that shows the day looks whether it has turned. */
const LOOK_MS = 60_000;

export class ServerDay {
	/** The server's time zone; null until it is known. */
	zone = $state<string | null>(null);
	/** Tells who shows the day that it has turned: at midnight, and when a hidden tab shows again. */
	#turned = createSubscriber((update) => {
		let day = this.#count();
		return pollWhileVisible(() => {
			if (day === this.#count()) return;
			day = this.#count();
			update();
		}, LOOK_MS);
	});
	#loading: Promise<void> | null = null;
	#warned = false;

	/** The zone when the browser's `Intl` knows it, else null (with one warning). */
	#known(zone: string | null): string | null {
		if (zone === null) return null;
		try {
			new Intl.DateTimeFormat('en-US', { timeZone: zone });
			return zone;
		} catch {
			if (!this.#warned)
				console.warn(`The browser does not know the server's time zone "${zone}"; its own counts.`);
			this.#warned = true;
			return null;
		}
	}

	/** Loads the zone once; a failure keeps the browser's, and is tried again at the next call. */
	load(): Promise<void> {
		this.#loading ??= unwrap(api.GET('/api/v1/rules/dates')).then(
			(found) => {
				this.zone = this.#known(found.time_zone);
			},
			() => {
				this.#loading = null;
			}
		);
		return this.#loading;
	}

	/** The zone as given (the tests'), without asking the API. */
	set(zone: string | null): void {
		this.zone = this.#known(zone);
		this.#loading = Promise.resolve();
	}

	/** Today as an ISO day, in the server's zone (the browser's until it is known); where the view
	 * reads it, it goes on with the day. */
	today(): string {
		this.#turned();
		return this.#count();
	}

	#count(): string {
		return isoDayIn(Date.now(), this.zone ?? browserZone());
	}
}

export const serverDay = new ServerDay();
