/**
 * The question before something unsaved is lost (web/DESIGN.md, "Saving and leaving"): one at a
 * time for the whole app, whoever holds it, a form of a page, a dialog over it or both.
 * `UnsavedGuard` asks it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */

/** What "Verwerfen" goes on with. */
export type Going = () => void | Promise<void>;

class UnsavedQuestion {
	/** The guard that shows the question; null while none stands. */
	owner = $state<string | null>(null);
	/** The guard whose "Verwerfen" lets a navigation go on: none asks about it again. */
	leaving: string | null = null;
	#going: Going | null = null;

	/** Ask as `guard` before `going`; a question that stands already goes on with this instead. */
	ask(guard: string, going: Going): void {
		this.#going = going;
		this.owner ??= guard;
	}

	/** The question of `guard` is answered, or the guard is gone: what it held goes nowhere. */
	close(guard: string): void {
		if (this.owner !== guard) return;
		this.owner = null;
		this.#going = null;
	}

	/** "Verwerfen": the question closes and what it held goes on. */
	async discard(guard: string): Promise<void> {
		const going = this.#going;
		this.close(guard);
		await going?.();
	}
}

export const unsaved = new UnsavedQuestion();
