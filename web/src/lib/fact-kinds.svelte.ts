/**
 * The kinds of facts as the API names them (`GET /fact-kinds`), in the catalog's order: what
 * each does and whose it is. The web UI holds only their labels (`identifiers.ts`); the lists
 * of kinds it offers come from here. Loaded once after signing in, before a page shows.
 */
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';

export type FactKind = components['schemas']['FactKindOut'];
export type Capability = FactKind['capabilities'][number];

class FactKinds {
	/** The kinds, empty until loaded. */
	list = $state<readonly FactKind[]>([]);
	#loading: Promise<void> | null = null;

	/** Loads the kinds once; a failure is tried again at the next call. */
	load(): Promise<void> {
		this.#loading ??= unwrap(api.GET('/api/v1/fact-kinds')).then(
			(kinds) => {
				this.list = kinds;
			},
			(error: unknown) => {
				this.#loading = null;
				throw error;
			}
		);
		return this.#loading;
	}

	/** The kinds as given (the tests' catalog), without asking the API. */
	set(kinds: readonly FactKind[]): void {
		this.list = kinds;
		this.#loading = Promise.resolve();
	}
}

export const factKinds = new FactKinds();
