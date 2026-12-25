/**
 * The signed-in user, in memory only. The session cookie is HTTP-only and never visible here; the
 * CSRF token comes from `GET /auth/me` or the sign-in answer and is lost on reload, when
 * `load()` fetches it again.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import { apiError, ApiError } from '#lib/api/problem.ts';
import { setSessionHooks } from '#lib/api/fetch.ts';
import type { components } from '#lib/api/schema.ts';

export type User = components['schemas']['UserOut'];
export type Right = components['schemas']['TokenRight'];
type SessionOut = components['schemas']['SessionOut'];
type Me = components['schemas']['Me'];

class Session {
	user = $state<User | null>(null);
	/** What the user may (`Me.rights`): the rights of their areas, and those of admins or of their
	 * roles (`manage:…`); from `GET /auth/me`, none until it is known. */
	rights = $state<ReadonlySet<Right>>(new Set());
	/** The version of Lekto that answers, from `GET /auth/me`; shown in the account's menu. */
	version = $state<string | null>(null);
	/** The link of the shortcut for iPhone, iPad and Mac (`LEKTO_UI_SHORTCUT_URL`); null: the server
	 * offers none, and the web UI shows nothing of it. */
	shortcutUrl = $state<string | null>(null);
	/** The currency of the instance (`LEKTO_LOCALE_CURRENCY`), which a new amount starts with; from
	 * `GET /auth/me`, Lekto's default until it is known. */
	currency = $state('EUR');
	/** Whether the shortcuts of a single character key act (`lib/shortcuts.ts`); the user's
	 * preference from `GET /auth/me`, on until it is known. */
	characterKeys = $state(true);
	/** The changes of `characterKeys` so far, and how many of them wait for their answer. */
	#keysChanges = 0;
	#keysWaiting = 0;
	#csrf: string | null = null;
	/** The user this tab knows, kept when the session ends: what it holds in memory is theirs. */
	#known: string | null = null;
	#another = false;

	/** Whether the user who signed in is another one than this tab knew before: the sign-in page
	 * then starts the app afresh, without what the tab holds in memory (the way back to a list,
	 * values it looked up). */
	get another(): boolean {
		return this.#another;
	}

	get isAdmin(): boolean {
		return this.user?.role === 'admin';
	}

	/** Whether the user may `right`: an admin everything, another user what their roles give. The
	 * API checks every call; this only keeps the UI from offering what it would refuse. */
	may(right: Right): boolean {
		return this.rights.has(right);
	}

	get csrfToken(): string | null {
		return this.#csrf;
	}

	/**
	 * Who is signed in, for a page that loads; null without a session. Where someone else signed
	 * in than this tab knew, the app starts afresh (`ask`) and no answer comes: nothing here goes
	 * on as them.
	 */
	async load(): Promise<Me | null> {
		const me = await this.ask();
		return me === 'another' ? new Promise(() => {}) : me;
	}

	/**
	 * Ask the server who is signed in; null without a session. The user object is replaced only
	 * when something about the user changed. Someone else than this tab knew (another tab signed
	 * them in): nothing is taken over, the app starts afresh (`SessionEvents.replaced`). Only the
	 * API's own "no session" (401) ends the session here: any other failure (a proxy answering 502
	 * while Lekto restarts) leaves user and token as they are and is thrown, like no answer at
	 * all.
	 */
	async ask(): Promise<Me | 'another' | null> {
		const { data, error, response } = await api.GET('/api/v1/auth/me');
		if (data) {
			if (this.#known !== null && this.#known !== data.user.id) {
				connected?.replaced();
				return 'another';
			}
			if (JSON.stringify(this.user) !== JSON.stringify(data.user)) this.user = data.user;
			if ([...this.rights].join() !== data.rights.join()) this.rights = new Set(data.rights);
			this.#known = data.user.id;
			this.#csrf = data.csrf_token;
			this.version = data.lekto_version;
			this.shortcutUrl = data.shortcut_url;
			this.currency = data.currency;
			// A change on its way has the last word.
			if (this.#keysWaiting === 0) this.characterKeys = data.preferences.character_keys;
			return data;
		}
		if (response.status !== 401) throw await apiError(response, error);
		this.clear();
		return null;
	}

	/** Take over a new session (sign-in answer). */
	start(signedIn: SessionOut): void {
		this.#another = this.#known !== null && this.#known !== signedIn.user.id;
		this.#known = signedIn.user.id;
		this.user = signedIn.user;
		this.#csrf = signedIn.csrf_token;
	}

	clear(): void {
		this.user = null;
		this.rights = new Set();
		this.version = null;
		this.shortcutUrl = null;
		this.characterKeys = true;
		this.#csrf = null;
	}

	/** Turn the shortcuts of a single character key on or off for the user, on every device.
	 * The switch follows at once; a failure puts it back and is thrown. Only the answer to the
	 * last change counts: an earlier one that comes late changes nothing. */
	async setCharacterKeys(on: boolean): Promise<void> {
		const change = ++this.#keysChanges;
		const before = this.characterKeys;
		this.characterKeys = on;
		this.#keysWaiting += 1;
		try {
			const saved = await unwrap(
				api.PUT('/api/v1/auth/me/preferences', { body: { character_keys: on } })
			);
			if (change === this.#keysChanges) this.characterKeys = saved.character_keys;
		} catch (failure) {
			if (change === this.#keysChanges) this.characterKeys = before;
			throw failure;
		} finally {
			this.#keysWaiting -= 1;
		}
	}

	/** Sign out on the server, then forget the session; also when the server says it has gone.
	 * While the server did not sign out (no answer, a 502 of a proxy) the session stays. */
	async logout(): Promise<void> {
		const { error, response } = await api.POST('/api/v1/auth/logout');
		if (!response.ok && response.status !== 401) throw await apiError(response, error);
		this.clear();
	}
}

export const session = new Session();

export interface SessionEvents {
	/** The session ended or never existed: sign in again. */
	unauthorized(): void;
	/** Someone else than this tab knew signed in in this browser (in another tab): start afresh. */
	replaced(): void;
}

let connected: SessionEvents | null = null;
let rechecking: Promise<void> | null = null;

/**
 * Ask the server anew who is signed in. The app asks when the tab comes to the front again or
 * the browser brings its page back, when the event stream reconnects and when the API refuses a
 * call for a right. Another user than before: start afresh (`replaced`); no
 * session any more: sign in again (`unauthorized`); the same user with another role or name: the
 * app follows. Without an answer nothing changes; the next occasion asks again.
 */
export function recheckSession(): Promise<void> {
	rechecking ??= (async () => {
		const before = session.user;
		try {
			const signedIn = await session.ask();
			if (before && !signedIn) connected?.unauthorized();
		} catch {
			// The API is not reachable right now.
		} finally {
			rechecking = null;
		}
	})();
	return rechecking;
}

/** Connect the API client to the session. */
export function connectSession({ unauthorized, replaced }: SessionEvents): void {
	connected = { unauthorized, replaced };
	setSessionHooks({
		csrfToken: () => session.csrfToken,
		refreshCsrfToken: async () => {
			const before = session.user;
			try {
				const signedIn = await session.ask();
				// As someone else, or after no one, the change is not repeated.
				return before && signedIn && signedIn !== 'another' ? session.csrfToken : null;
			} catch (error) {
				if (error instanceof ApiError) return null;
				throw error;
			}
		},
		unauthorized: () => {
			session.clear();
			unauthorized();
		},
		// A right taken from the user meanwhile: the app stops offering what it allowed.
		rightRefused: () => void recheckSession()
	});
}
