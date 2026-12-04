/**
 * Reading a document with the vision language model (`POST /documents/{id}/vision`): when a
 * person may ask for it, why it is advised (`GET /documents/{id}/reading`), and what the model
 * reads by itself as set. The page images leave for the endpoint `GET /pipeline` names.
 */
import { formatList, formatNumber } from '#lib/i18n.ts';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { reprocessable, type GraphNode, type Processing } from '#lib/pipeline.ts';

export type Vision = components['schemas']['VisionOut'];
export type Reading = components['schemas']['ReadingOut'];

/**
 * Whether the document can be read with the model now: one is configured, nothing is being
 * processed, and processing may start again from OCR (not past a failed node).
 */
export function visionAvailable(
	vision: Vision | null,
	graph: readonly GraphNode[],
	processing: Processing
): boolean {
	return (
		vision !== null &&
		processing.status !== 'processing' &&
		reprocessable(graph, processing).includes('ocr')
	);
}

/**
 * What the model reads by itself in a run from the text recognition on, as set
 * (`LEKTO_VLM_READ`), in words; null where it reads only when a person asks. A reprocessing
 * says so before it starts (Tobi, 04.12.2026).
 */
export function readBySetting(vision: Vision | null): string | null {
	if (!vision || vision.read === 'request') return null;
	const { endpoint, model } = vision;
	return vision.read === 'primary'
		? m.reprocess_vision_primary({ endpoint, model })
		: m.reprocess_vision_fallback({ endpoint, model });
}

/** Why reading the document with the model is advised, in words; null if it is not. */
export function adviceText(reading: Reading | null): string | null {
	if (!reading?.advice) return null;
	if (reading.advice === 'no_text') return m.vision_advice_no_text();
	if (reading.advice === 'nothing_recognised') return m.vision_advice_nothing_recognised();
	const pages = reading.pages.filter((page) => page.poor).map((page) => formatNumber(page.page));
	return m.vision_advice_poor_page({ pages: formatList(pages) });
}
