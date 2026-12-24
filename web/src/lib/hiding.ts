/** Hiding a document from lists, the search and the counts, and showing it again
 * (docs/use/documents.md, "Resubmission and retention"); each says so. */
import { toast } from 'svelte-sonner';
import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';

type Named = Pick<components['schemas']['DocumentDetails'], 'id' | 'title'>;

export async function hideDocument({ id, title }: Named): Promise<void> {
	await unwrap(api.PUT('/api/v1/documents/{id}/hidden', { params: { path: { id } } }));
	toast.success(m.hidden_one({ title: quoted(title) }));
}

export async function showDocument({ id, title }: Named): Promise<void> {
	await unwrap(api.DELETE('/api/v1/documents/{id}/hidden', { params: { path: { id } } }));
	toast.success(m.unhidden_one({ title: quoted(title) }));
}
