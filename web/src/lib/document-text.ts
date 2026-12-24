/** The text of a document, read in the pieces the API gives. */
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';

type Piece = components['schemas']['DocumentTextOut'];

/** The text of the document `id` from the start, up to `most` characters, in pieces as large as
 * the API gives them; with its total length. */
export async function readText(id: string, most: number): Promise<{ text: string; total: number }> {
	let offset: number | null = 0;
	let text = '';
	let total = 0;
	while (offset !== null && text.length < most) {
		const piece: Piece = await unwrap(
			api.GET('/api/v1/documents/{id}/text', { params: { path: { id }, query: { offset } } })
		);
		text += piece.text;
		total = piece.total_length;
		offset = piece.next_offset ?? null;
	}
	return { text, total };
}
