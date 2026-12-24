/**
 * The fields of a file in an intake folder (`lekto.core.domain.folder_intake`): the subfolder
 * it lay in, its name and its type. Folder rules ask them, document rules ask the first two
 * as "Ordner: …" of the file a document came as; both in the same words and comparisons.
 */
import type { components } from '#lib/api/schema.ts';
import { everyOf } from '#lib/every-of.ts';
import { m } from '#lib/paraglide/messages.js';

export type FolderField = components['schemas']['FolderField'];
export type FolderOperator = components['schemas']['FolderOperator'];
export type FileType = components['schemas']['FileType'];

/** The comparisons of a file's fields (`x-folder-operators` of the API), the same in a folder
 * rule and in a document rule; a new condition starts with the first: a subfolder with a
 * pattern (`**`/post), a name with a part of it. */
const PATH: readonly FolderOperator[] = ['matches', 'contains', 'is', 'starts_with', 'ends_with'];
const NAME: readonly FolderOperator[] = ['contains', 'is', 'starts_with', 'ends_with', 'matches'];
export const FOLDER_FIELD_OPERATORS: Record<FolderField, readonly FolderOperator[]> = {
	subfolder: PATH,
	filename: NAME,
	file_type: ['is']
};

/** A file's fields by name ("Unterordner", "Dateiname"): the same words in both kinds of rule. */
export const FOLDER_FIELD_LABELS: Record<FolderField, () => string> = {
	subfolder: m.folder_rule_field_subfolder,
	filename: m.folder_rule_field_filename,
	file_type: m.folder_rule_field_file_type
};

export const FILE_TYPES = everyOf<FileType>()(['pdf', 'image', 'mail']);

const FILE_TYPE_LABELS: Record<FileType, () => string> = {
	pdf: m.folder_file_type_pdf,
	image: m.folder_file_type_image,
	mail: m.folder_file_type_mail
};

/** A type of file in words ("PDF", "Bild", "Mail"); an unknown one as it is. */
export const fileTypeLabel = (value: string): string =>
	(FILE_TYPE_LABELS as Record<string, (() => string) | undefined>)[value]?.() ?? value;
