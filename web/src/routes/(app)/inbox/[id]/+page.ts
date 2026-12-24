import { redirect } from '@sveltejs/kit';
import type { PageLoad } from './$types';
import { documentHref } from '#lib/addresses.ts';

// The inbox opens a document in the document view, which keeps its place among the inbox's.
export const load: PageLoad = ({ params }) => {
	redirect(307, documentHref(params.id, 'inbox'));
};
