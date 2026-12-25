// Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';
import { TYPING_PAUSE_MS } from '#lib/coalesce.ts';

type Hit = components['schemas']['SearchResultItem']['document'];
type Listed = components['schemas']['DocumentPage']['items'][number];

/** How many of the newest documents a picker offers before one types, and how many hits after. */
const RECENT_LIMIT = 50;
const HIT_LIMIT = 20;

/** The newest documents a picker offers before one types; `types`: of these document types only. */
export async function newestDocuments(
	types?: readonly string[] | null,
	limit = RECENT_LIMIT
): Promise<Listed[]> {
	const query = { limit, document_type_id: types ? [...types] : undefined };
	return (await unwrap(api.GET('/api/v1/documents', { params: { query } }))).items;
}

/**
 * The documents a picker shows for what was typed: the words of all documents (no meaning, at
 * most `HIT_LIMIT`), and where the search does not answer, those of the newest ones whose title holds
 * the text. For an effect that reads the text: it returns the effect's cleanup. What was found
 * before stays until the answer is there; without a text nothing is found (`null`: show the
 * newest), nor where neither answers.
 */
export function searchTyped<T extends { title: string }>(
	typed: string,
	to: {
		/** The newest documents, to fall back on; null: not read. */
		recent: () => readonly T[] | null;
		/** What the picker keeps of a hit. */
		read: (document: Hit) => T;
		show: (found: T[] | null) => void;
	}
): (() => void) | undefined {
	const text = typed.trim();
	if (!text) {
		to.show(null);
		return undefined;
	}
	let current = true;
	const timer = setTimeout(() => {
		void unwrap(
			api.POST('/api/v1/documents/search', {
				params: { query: { limit: HIT_LIMIT, semantic_ratio: 0 } },
				body: { q: text }
			})
		).then(
			(page) => {
				if (current) to.show(page.items.map((item) => to.read(item.document)));
			},
			() => {
				const wanted = text.toLocaleLowerCase();
				if (!current) return;
				const recent = to.recent();
				to.show(recent?.filter((item) => item.title.toLocaleLowerCase().includes(wanted)) ?? null);
			}
		);
	}, TYPING_PAUSE_MS);
	return () => {
		current = false;
		clearTimeout(timer);
	};
}
