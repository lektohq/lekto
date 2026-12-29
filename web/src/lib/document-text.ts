/** The text of a document, read in the pieces the API gives. */
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';

type Piece = components['schemas']['DocumentTextOut'];

/** The pieces of the text of the document `id`, as large as the API gives them. */
async function* pieces(id: string): AsyncGenerator<Piece> {
	let offset: number | null = 0;
	while (offset !== null) {
		const piece: Piece = await unwrap(
			api.GET('/api/v1/documents/{id}/text', { params: { path: { id }, query: { offset } } })
		);
		yield piece;
		offset = piece.next_offset ?? null;
	}
}

/** The text of the document `id` from the start, up to `most` characters; with its total
 * length. */
export async function readText(id: string, most: number): Promise<{ text: string; total: number }> {
	let text = '';
	let total = 0;
	for await (const piece of pieces(id)) {
		text += piece.text;
		total = piece.total_length;
		if (text.length >= most) break;
	}
	return { text, total };
}

/** The whole text of the document `id`; null where it is longer than `most` characters, which
 * its first piece says. */
export async function readWhole(id: string, most: number): Promise<string | null> {
	let text = '';
	for await (const piece of pieces(id)) {
		if (piece.total_length > most) return null;
		text += piece.text;
	}
	return text;
}
