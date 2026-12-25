// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.

import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';
import { without } from '#lib/entries.ts';
import { session } from '#lib/session.svelte.ts';

type Token = components['schemas']['TokenOut'];

/** The longest name of a token the API takes (`tests/api-limits.test.ts`). */
export const TOKEN_NAME_MAX = 100;

/** A token was created or revoked: the cards of the tab API-Tokens load their lists anew. */
export const tokenChanges = $state({ version: 0 });

export function tokensChanged(): void {
	tokenChanges.version++;
}

/**
 * The caller's API tokens, read once for everything that shows them or asks whether one
 * exists: the list of the tab API-Tokens, the shortcut's card beside it, the hint of the upload
 * dialog. Read again as one of these cards opens, after a change (`tokensChanged`) and for
 * another user.
 */
class Tokens {
	/** Null until read for the user signed in; kept where a later read fails. */
	list = $state<Token[] | null>(null);
	/** Why the last read failed; null when it did not. */
	failure = $state<unknown>(null);
	#read: string | null = null;
	#reading: Promise<void> = Promise.resolve();
	/** Whether the last read is still on its way. */
	#waiting = false;
	/** Whose tokens `list` holds. */
	#owner: string | null = null;

	/** The user signed in and the state of their tokens: what a read is for. */
	#wanted(): string {
		return `${session.user?.id ?? ''}:${tokenChanges.version}`;
	}

	/** Read the list, unless it was read for this user and this state of the tokens; `again`:
	 * also then (a card that opens, "Erneut versuchen"). A read on its way serves everyone who
	 * asks. Called in an effect, it runs again after a change. */
	load(again = false): Promise<void> {
		const wanted = this.#wanted();
		if (this.#read === wanted && (this.#waiting || !again)) return this.#reading;
		const owner = session.user?.id ?? '';
		if (this.#owner !== owner) [this.#owner, this.list, this.failure] = [owner, null, null];
		[this.#read, this.#waiting] = [wanted, true];
		const answered = (take: () => void) => {
			if (this.#wanted() !== wanted) return; // of before a change, or another user's
			this.#waiting = false;
			take();
		};
		this.#reading = unwrap(api.GET('/api/v1/auth/tokens')).then(
			(list) => answered(() => ([this.list, this.failure] = [list, null])),
			(failure: unknown) => answered(() => (this.failure = failure))
		);
		return this.#reading;
	}

	/** The token `id` is revoked, without it every token: gone at once, while the list is read
	 * again. */
	revoked(id?: string): void {
		if (this.list) this.list = id === undefined ? [] : without(this.list, id);
		tokensChanged();
	}

	/** Whether a token that only uploads exists (the shortcut is set up); null while that is
	 * not known: not read yet, or the last read failed. */
	get hasUploadToken(): boolean | null {
		if (this.failure !== null) return null;
		return this.list?.some((token) => token.scope === 'upload') ?? null;
	}
}

export const tokens = new Tokens();
