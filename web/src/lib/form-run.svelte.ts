import { describeError } from '#lib/errors.ts';

/** The action of a form as it runs: `busy` meanwhile (a second start does nothing), the `error`
 * described once it throws. */
export class FormRun {
	busy = $state(false);
	error = $state<string | null>(null);

	/** Forgets what the last run said. */
	clear(): void {
		this.error = null;
	}

	/** Runs `action`, then `ondone` once it resolves. Resolves to what was thrown, or `null`. */
	async start(action: () => Promise<void>, ondone: () => void): Promise<unknown> {
		if (this.busy) return null;
		this.busy = true;
		this.error = null;
		try {
			await action();
			ondone();
			return null;
		} catch (problem) {
			this.error = describeError(problem);
			return problem;
		} finally {
			this.busy = false;
		}
	}
}
