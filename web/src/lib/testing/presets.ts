import type { PresetPreview, PresetThing } from '#lib/presets.ts';

/** A thing of a preset's preview: a document type „Rechnung“ to make, unless `given` says
 * otherwise. */
export function presetThingOf(given: Partial<PresetThing> = {}): PresetThing {
	return {
		kind: 'document_type',
		name: 'Rechnung',
		line: 1,
		file: null,
		target: 'create',
		status: 'new',
		existing_id: null,
		differences: [],
		settings: {},
		here: null,
		skipped: [],
		needs: [],
		refused: null,
		overwrite: false,
		in_preset: true,
		...given
	};
}

type Reference = PresetPreview['references'][number];

/** What a preset names without bringing it along: the placeholder of a contact nothing stands
 * for yet, unless `given` says otherwise. */
export function presetReferenceOf(given: Partial<Reference> = {}): Reference {
	return {
		kind: 'contact',
		name: 'Stadtwerke',
		placeholder: true,
		existing_id: null,
		target: null,
		id: null,
		...given
	};
}

/** The preview of a preset with these things. */
export function presetPreviewOf(
	things: PresetThing[],
	references: Reference[] = []
): PresetPreview {
	return { things, references, notes: [] };
}
