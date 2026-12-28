// Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.

/** The first wait before the event stream is opened again after the API closed it. */
export const RETRY_FIRST_MS = 5_000;
/** The longest wait: a server that is down keeps being asked once a minute. */
export const RETRY_MAX_MS = 60_000;
/** How far a wait is spread either way, of itself. */
const SPREAD = 0.2;

/**
 * How long to wait before the next attempt after `failures` attempts in a row failed: doubled
 * each time up to `RETRY_MAX_MS`, and spread by `SPREAD` either way.
 */
export function retryDelay(failures: number, random: () => number = Math.random): number {
	const base = Math.min(RETRY_MAX_MS, RETRY_FIRST_MS * 2 ** Math.max(0, failures - 1));
	return Math.round(base * (1 - SPREAD + 2 * SPREAD * random()));
}

/** Where a tab keeps how often it asked a server that cannot be reached: it outlives a reload,
 * which is how the error page asks again. */
const KEPT = 'lekto.retry';
const NONE = { failures: 0, at: 0, until: 0 };
let memory = NONE;

function kept(): typeof NONE {
	try {
		const found: unknown = JSON.parse(sessionStorage.getItem(KEPT) ?? 'null');
		if (found && typeof found === 'object') {
			const { failures, at, until } = found as Record<string, unknown>;
			if (typeof failures === 'number' && typeof at === 'number' && typeof until === 'number')
				return { failures, at, until };
		}
	} catch {
		// No storage (a private window), or not ours: what this page remembers.
	}
	return memory;
}

/** A moment this near is over: what fails now waits for the next. */
const OVER_MS = 250;

/**
 * How long to wait before asking a server that cannot be reached again by itself (a page or a
 * card that could not load, web/DESIGN.md "App"): the waits of the event stream, one count for
 * everything in the tab that asks, and one moment. The cards of a page that failed together ask
 * together. The count starts over once nothing had to ask for a while. A moment further off than
 * any wait reaches is none: the clock was set back meanwhile.
 */
export function nextRetry(now: number = Date.now(), random: () => number = Math.random): number {
	const before = kept();
	const rest = before.until - now;
	if (rest > OVER_MS && rest <= RETRY_MAX_MS * (1 + SPREAD)) return rest;
	const failures = now - before.at > 2 * RETRY_MAX_MS ? 1 : before.failures + 1;
	const wait = retryDelay(failures, random);
	memory = { failures, at: now, until: now + wait };
	try {
		sessionStorage.setItem(KEPT, JSON.stringify(memory));
	} catch {
		// Kept in memory then.
	}
	return wait;
}

/** Forget the count (for tests). */
export function forgetRetries(): void {
	memory = NONE;
	try {
		sessionStorage.removeItem(KEPT);
	} catch {
		// Nothing was kept.
	}
}
