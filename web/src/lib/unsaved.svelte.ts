/**
 * The question before something unsaved is lost (web/DESIGN.md, "Saving and leaving"): one at a
 * time for the whole app, whoever holds it, a form of a page, a dialog over it or both.
 * `UnsavedGuard` asks it, before a navigation or before what loses the form otherwise
 * (`before`: signing out).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */

/** What "Verwerfen" goes on with. */
export type Going = () => void | Promise<void>;

class UnsavedQuestion {
	/** The guard that shows the question; null while none stands. */
	owner = $state<string | null>(null);
	#going: Going | null = null;
	/** What hears that the person stays. */
	#staying: (() => void) | null = null;
	/** The guards that stand, each with whether it holds something. */
	#guards = new Map<string, () => boolean>();
	#leaving = false;
	#awaited = 0;

	/** Whether something leaves already: no guard asks about it (again). */
	get leaving(): boolean {
		return this.#leaving;
	}

	/** `guard` stands from now on, `dirty` tells whether it holds something unsaved; what is
	 * returned ends it. */
	stand(guard: string, dirty: () => boolean): () => void {
		this.#guards.set(guard, dirty);
		return () => {
			this.#guards.delete(guard);
			this.close(guard);
			this.arrived();
		};
	}

	/** Ask as `guard` before `going`; a question that stands already goes on with this instead.
	 * `staying` hears that the person stays. */
	ask(guard: string, going: Going, staying: (() => void) | null = null): void {
		this.#staying?.();
		this.#going = going;
		this.#staying = staying;
		this.owner ??= guard;
	}

	/** The question of `guard` is answered, or the guard is gone: what it held goes nowhere. */
	close(guard: string): void {
		if (this.owner !== guard) return;
		const staying = this.#staying;
		this.owner = null;
		this.#going = null;
		this.#staying = null;
		staying?.();
	}

	/** "Verwerfen": the question closes and what it held goes on. */
	async discard(guard: string): Promise<void> {
		const going = this.#going;
		this.#staying = null;
		this.close(guard);
		await going?.();
	}

	/** Go on with what ends the form without a navigation to hold back (signing out): asked first
	 * while something is unsaved. Resolves to whether it went on. */
	async before(going: Going): Promise<boolean> {
		const holding = [...this.#guards].find(([, dirty]) => dirty())?.[0];
		if (holding === undefined) {
			await this.pass(going);
			return true;
		}
		return new Promise((resolve, reject) => {
			this.ask(
				holding,
				() => this.pass(going).then(() => resolve(true), reject),
				() => resolve(false)
			);
		});
	}

	/** Go on without a question: no guard holds up what `going` leads to. One that returns nothing
	 * (the browser goes back, the page loads anew) lasts until a navigation has arrived. */
	async pass(going: Going): Promise<void> {
		this.#leaving = true;
		this.#awaited += 1;
		let lasting = false;
		try {
			const gone = going();
			lasting = gone === undefined;
			await gone;
		} finally {
			this.#awaited -= 1;
			if (!lasting) this.arrived();
		}
	}

	/** A navigation has arrived, or what led to one is over: the guards ask again. */
	arrived(): void {
		if (this.#awaited === 0) this.#leaving = false;
	}
}

export const unsaved = new UnsavedQuestion();

/** Load the app anew; what is unsaved asks before. */
export const reloadApp = () => unsaved.before(() => window.location.reload());
