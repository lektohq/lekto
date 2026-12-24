import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import type { components } from '#lib/api/schema.ts';
import { newestDocuments } from '#lib/document-search.ts';
import { reasonsText } from '#lib/reasons.ts';

type Schemas = components['schemas'];
type Preview = Schemas['TemplatePreviewOut'];

/**
 * Why a template is invalid, as the preview says it: in the user's language where the reason
 * has a code (a value templates do not know), else the words of the template engine, which
 * the API gives as text.
 */
export function previewError(preview: Pick<Preview, 'error' | 'error_reason'>): string | null {
	if (!preview.error) return null;
	return preview.error_reason ? reasonsText([preview.error_reason], preview.error) : preview.error;
}

type FieldType = Schemas['FieldType'];

/** What a preview asks of the field its template sets or computes: by its id, or one not saved
 * yet (no id, a template field's) by its data type. */
export function targetParams(target: { id: string; data_type: FieldType } | null | undefined): {
	field_id?: string;
	data_type?: FieldType;
} {
	if (!target) return {};
	return target.id ? { field_id: target.id } : { data_type: target.data_type };
}

export interface PreviewQuestion {
	template: string;
	purpose: Schemas['TemplatePreviewIn']['purpose'];
	/** The type whose fields the template may use; none for a rule's or a type not saved yet. */
	documentType: string | null | undefined;
	/** The field it sets or computes. */
	target: Parameters<typeof targetParams>[0];
	/** The trigger `date` of its rule. */
	date: Schemas['TemplatePreviewIn']['date'];
	/** The document it is shown with; none: only its check. */
	document: string | null;
}

/** The server's check of a template, and what it gives with a document. */
export function askPreview(question: PreviewQuestion): Promise<Preview> {
	return unwrap(
		api.POST('/api/v1/templates/preview', {
			body: {
				template: question.template,
				document_type_id: question.documentType ?? null,
				purpose: question.purpose,
				...targetParams(question.target),
				...(question.document ? { document_id: question.document } : {}),
				...(question.date ? { date: question.date } : {})
			}
		})
	);
}

/** The newest documents a template is shown with: of its types (a template field's), else of its
 * type (a title pattern's); where there are none, of any. At most `limit`. */
export async function newestReferences(
	documentTypes: readonly string[] | null | undefined,
	documentType: string | null | undefined,
	limit?: number
) {
	const types = documentTypes?.length ? documentTypes : documentType ? [documentType] : null;
	const found = types ? await newestDocuments(types, limit) : [];
	return found.length > 0 ? found : newestDocuments(null, limit);
}
