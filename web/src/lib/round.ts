/**
 * Requests in rounds: whoever asks for the same within a round shares one request, also once its
 * answer is there. `begin()` starts a new round, in which everything is asked for anew; a request
 * that failed is not kept, the next one to ask tries again.
 *
 *     const round = new Round();
 *     const countOf = (query: Query) =>
 *         round.once(['count', query], () => unwrap(api.GET('/api/v1/documents/count', …)));
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */
export class Round {
	#asked = new Map<string, Promise<unknown>>();

	/** What was asked for so far may have changed. */
	begin(): void {
		this.#asked = new Map();
	}

	/** What `ask` answers for `what` (told apart by its JSON), asked once in this round. */
	once<T>(what: unknown, ask: () => Promise<T>): Promise<T> {
		const key = JSON.stringify(what);
		const asked = this.#asked;
		const known = asked.get(key) as Promise<T> | undefined;
		if (known) return known;
		const answer = ask();
		asked.set(key, answer);
		answer.catch(() => asked.delete(key));
		return answer;
	}
}
