// The requests to the language model a webhook may answer in its place, in words: in its dialog, its
// badge and its log, and in a reason that names one.
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { own } from '#lib/utils.ts';

export type ModelCall = components['schemas']['ModelCallKind'];

export const MODEL_CALL_LABELS: Record<ModelCall, () => string> = {
	propose: m.webhook_model_call_propose,
	extract: m.webhook_model_call_extract
};

/** A model call by its name; one this UI does not know yet by its code. */
export function modelCallLabel(kind: string): string {
	return own<() => string>(MODEL_CALL_LABELS, kind)?.() ?? kind;
}
