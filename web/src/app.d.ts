// See https://svelte.dev/docs/kit/types#app.d.ts
declare global {
	namespace App {
		interface Error {
			message: string;
			/** The page could not load because no answer came (`hooks.client.ts`). */
			offline?: boolean;
			/** No answer of Lekto came: the server may be restarting (`hooks.client.ts`). */
			unreachable?: boolean;
		}
		// interface Locals {}
		// interface PageData {}
		// Read and written through `lib/entry-state.ts`.
		interface PageState {
			/** The user whose entry it is: it counts for no one else. */
			by?: string;
			/** The words of the documents' search (`lib/words.ts`), never in the address. */
			words?: string;
			/** The sort the documents' list stands in where its address names none (`lib/listing.ts`). */
			sort?: string;
			/** The same for the hits of a lens's words, where the entry holds none. */
			hitsSort?: string;
			/** The open Beam (`lib/beam.svelte.ts`). */
			beam?: import('#lib/beam.svelte.ts').BeamState;
			/** Where one stood in the list this entry comes back to (`lib/list-place.svelte.ts`). */
			place?: import('#lib/list-place.svelte.ts').Place;
			/** The place a jump came from (`lib/way-back.ts`). */
			from?: { label: string };
			/** The open identifier whose dialog is open (`IdentifiersPanel`). */
			identifier?: { kind: import('#lib/identifiers.ts').IdentifierKind; ref: string };
			/** The cases behind a number of the holders' evaluation (`HolderEvaluationCard`). */
			holders?: import('#lib/holder-cases.ts').HolderCases;
			/** U's wish to open the inbox's dialog "Hochladen"; the inbox takes it out (`GlobalShortcuts`). */
			upload?: true;
		}
		// interface Platform {}
	}
}

export {};
