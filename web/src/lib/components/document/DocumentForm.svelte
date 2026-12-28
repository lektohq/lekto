<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import { fieldId, fieldKey, isCheckField } from '#lib/check-fields.ts';
	import { PAGES } from '#lib/addresses.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import FileText from '@lucide/svelte/icons/file-text';
	import Globe from '@lucide/svelte/icons/globe';
	import Layers from '@lucide/svelte/icons/layers';
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Shapes from '@lucide/svelte/icons/shapes';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import { untrack, type Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import { moveTargets, retryProcessing } from '#lib/components/document/actions.ts';
	import FieldGroup from '#lib/components/document/FieldGroup.svelte';
	import FieldShell from '#lib/components/document/FieldShell.svelte';
	import FilingBox from '#lib/components/document/FilingBox.svelte';
	import PaneHead from '#lib/components/document/PaneHead.svelte';
	import ProposeDialog from '#lib/components/document/ProposeDialog.svelte';
	import SearchSelect, { type SearchOption } from '#lib/components/SearchSelect.svelte';
	import GroupChips from '#lib/components/GroupChips.svelte';
	import FieldValueInput from '#lib/components/FieldValueInput.svelte';
	import ComputedField from '#lib/components/document/ComputedField.svelte';
	import ChangeDialog from '#lib/components/ChangeDialog.svelte';
	import ChangePreview from '#lib/components/document/ChangePreview.svelte';
	import RuleReviews from '#lib/components/document/RuleReviews.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { DocumentProposals } from '#lib/document-proposals.svelte.ts';
	import { FieldMarks } from '#lib/field-marks.svelte.ts';
	import { pressOnKey } from '#lib/key-shortcut.ts';
	import { isEnterInField, SHORTCUTS } from '#lib/shortcuts.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import {
		fieldEvidence,
		keepsForm,
		outOfReach,
		placesApply,
		type Mark,
		type Place,
		type Review
	} from '#lib/document-view.ts';
	import { describeError, formErrors, reportError } from '#lib/errors.ts';
	import TrashTwin from '#lib/components/document/TrashTwin.svelte';
	import { TONE_TEXT } from '#lib/tones.ts';
	import { trashTwin } from '#lib/trash.ts';
	import { factsSummary } from '#lib/facts.ts';
	import {
		confirmHint,
		initialChoice,
		leftText,
		openFiling,
		type Filing,
		type Viewer
	} from '#lib/filing.ts';
	import type { ApiValue } from '#lib/fields.ts';
	import {
		draftKeys,
		draftValue,
		keptTopic,
		put,
		sameIn,
		startDraft,
		storedDraft,
		type Draft,
		type DraftKey
	} from '#lib/document-draft.ts';
	import {
		fieldsFor,
		spaceOptions,
		type FieldDefinition,
		type Lookup
	} from '#lib/masterdata.svelte.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { labelled, reasonsText } from '#lib/reasons.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { withMade } from '#lib/picking.ts';
	import { quoted, formatNumber } from '#lib/i18n.ts';
	import {
		isRuleField,
		readAnew,
		type ReviewValue,
		BASIC_FIELDS,
		isBasicField
	} from '#lib/review.ts';
	import { weekdayDate } from '#lib/resubmission.ts';
	import { session } from '#lib/session.svelte.ts';
	import { openSpaceCheck, suggestedSpace, unseenBy, unseenHere } from '#lib/space-suggestion.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { cn } from '#lib/utils.ts';
	import { above, normalise, ofScope } from '#lib/tags.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
	import DateInput from '#lib/components/DateInput.svelte';

	type Document = components['schemas']['DocumentDetails'];
	type Patch = components['schemas']['DocumentPatch'];
	type Preview = components['schemas']['DocumentPreviewOut'];
	type Confirm = components['schemas']['ConfirmRequest'];

	// The metadata of a document in three groups: basics, global fields, the fields of its
	// type. While it waits in the inbox, the open fields are cards and "Confirm" decides them
	// all at once (with any other change); otherwise a change is shown as a dry run before it
	// is saved. Hovering a field marks its quote on the pages (`onmarks`) and in the text
	// (`onquotes`), a click on the page of a quote jumps there (`onreveal`).
	let {
		document,
		lookup,
		review,
		editable,
		next = null,
		onsaved,
		onconfirmed,
		onmarks,
		onquotes,
		onreveal,
		onenabled,
		factCounts = null,
		factsHref = '',
		onmove,
		onleave,
		onreplaced,
		end
	}: {
		document: Document;
		lookup: Lookup;
		/** What the model proposed: editors and admins only, else null. */
		review: Review | null;
		editable: boolean;
		/** The document offered to open after confirming: the inbox's next one that waits for a
		 * decision. */
		next?: string | null;
		onsaved: (document: Document) => void;
		/** After confirming: the document to open next, or null for the inbox. */
		onconfirmed: (next: string | null) => void;
		onmarks: (marks: Mark[]) => void;
		/** The quotes of the fields marked, to mark in the text. */
		onquotes?: (quotes: string[]) => void;
		onreveal: (place: Place) => void;
		/** A choice of who maintains contacts enabled the topic at the contact: the master data
		 * changed. */
		onenabled?: () => void;
		/** What the document shows of its contact, counted; a chip at the contact leads there. */
		factCounts?: { evidence: number; unknown: number; codes: number } | null;
		/** Where the facts are: the other pane of the document tab. */
		factsHref?: string;
		/** "Move" in the filing box: the move dialog of the document's head. */
		onmove?: () => void;
		/** Saved, and the rules filed it out of the caller's reach: the page leaves the way the
		 * person came (web/DESIGN.md, "Navigation between list and detail"). */
		onleave?: () => void;
		/** Its file lay in the trash, and the old document there took its place (`TrashTwin`):
		 * the page shows that one. */
		onreplaced?: (id: string) => void;
		/** At the end of the head: the pane's switch. */
		end?: Snippet;
	} = $props();

	// The chip's text: what there is, counted; nothing for none.
	const factsChip = $derived(factCounts ? factsSummary(factCounts) : '');

	// What the inputs hold, a field by its name in checks (`lib/document-draft.ts`).
	let draft = $state(untrack(() => storedDraft(document, lookup.fields)));
	let openNext = $state(true);
	let busy = $state(false);
	let preview = $state<Preview | null>(null);
	let patch = $state<Patch>({});
	let fieldErrors = $state<Record<string, string>>({});
	// Fields that show what cannot be read, a period as it is written or a date typed in part; the
	// form does not save or confirm while there is one (`PeriodInput`, `DateInput`).
	let unreadable = $state<Record<string, boolean>>({});
	const blocked = $derived(Object.values(unreadable).some(Boolean));
	// Discarded: the fields are drawn again, which drops what was typed in part.
	let resets = $state(0);
	let formError = $state<string | null>(null);

	const evidence = $derived(fieldEvidence(review));
	const openChecks = $derived(review ? review.open.flatMap((node) => node.fields) : []);
	const failedNode = $derived(review?.open.find((node) => node.outcome === 'failed') ?? null);
	// Held red because its file lies in the trash: the old one there (null: unseen).
	const twin = $derived(failedNode ? trashTwin(failedNode.reasons) : undefined);
	const reviewing = $derived(
		review !== null && review.open.length > 0 && document.lane !== 'green' && document.confirmable
	);
	// The fields still to decide, counted in the head.
	const undecided = $derived([...evidence.values()].filter((entry) => entry.open).length);
	const decisions = $derived(openChecks.filter((check) => !isRuleField(check.field)));
	const ruleNotes = $derived(
		openChecks.filter((check) => isCheckField(check.field, 'review', 'title'))
	);
	// Uncertain nodes without a field of their own (no language model, nothing recognised).
	const nodeNotes = $derived(
		review?.open.filter((node) => node.outcome === 'uncertain' && node.fields.length === 0) ?? []
	);
	const hasSpace = $derived(
		reviewing && openChecks.some((check) => isCheckField(check.field, 'space'))
	);
	// Something to confirm. A failed node alone is repeated, not confirmed; its document can
	// still be changed (dry run and save). A judge that recognised nothing leaves its fields to
	// decide: those are confirmed, as an uncertain one's.
	const confirming = $derived(reviewing && (!failedNode || decisions.length > 0 || hasSpace));
	// The space Lekto suggests (the judge's open check): chosen from the start.
	const spaceSuggestion = $derived(hasSpace ? suggestedSpace(review?.open ?? []) : null);
	// Whom the document names who would not see it where the check leads (a warning).
	const spaceUnseen = $derived(hasSpace ? unseenBy(review?.open ?? []) : []);
	// The same when the judge settled the space by itself (a green document stays, or moved).
	const settledUnseen = $derived(
		hasSpace ? [] : unseenHere(review?.nodes ?? [], document.space_id, lookup)
	);
	const viewer: Viewer = $derived({ id: session.user?.id, admin: session.isAdmin });
	// Who may create a contact or a type from the search or from the model's proposal; who edits
	// the document but may not, proposes its name instead (`proposals.ts`).
	const createsContacts = $derived(session.may('manage:contacts_create'));
	const createsTypes = $derived(session.may('manage:document_types_create'));
	const proposesContacts = $derived(editable && !createsContacts);
	const proposesTypes = $derived(editable && !createsTypes);
	// Confirmed into a space the caller edits (an admin: any), or handed over into another user's
	// personal space.
	const spaceChoices = $derived(spaceOptions(lookup.spaces, lookup.users, session.user));
	// The filing box while the space check waits: the choices the signals offer.
	const filing: Filing | null = $derived.by(() => {
		const check = hasSpace ? openSpaceCheck(review?.open ?? []) : null;
		return check ? openFiling(check, document.space_id, lookup, viewer, spaceChoices) : null;
	});
	// "Another space": the caller's other choices.
	const otherChoices = $derived(
		spaceChoices.filter(
			(option) =>
				option.value !== document.space_id &&
				!filing?.options.some((offered) => offered.value === option.value)
		)
	);
	// Where the document goes on confirming: empty while nothing is chosen.
	const spaceTarget = $derived(draft.space === 'other' ? draft.other_space : draft.space);
	// "Move" in the filing box: there is somewhere to move it (the head's button says the same).
	const canMove = $derived(moveTargets(lookup, session.user, document.space_id).length > 0);
	const filingHint = $derived(
		filing ? confirmHint(spaceTarget, document.space_id, lookup, viewer) : null
	);

	// What the form started with, or last followed: what the person changed since is theirs.
	// `stored` is the document as it was then.
	let start = $state.raw<{ id: string; draft: Draft; stored: Draft } | null>(null);
	// The fields the person changed whose stored value changed meanwhile: theirs stays, and the
	// field names the new one.
	let overtaken = $state<DraftKey[]>([]);
	// What the form held when `patch` was made of it, and while it is saved or confirmed
	// (`saving`): what the person types after that is not in it.
	let sent: Draft | null = null;
	let saving = $state.raw<Draft | null>(null);
	// Who left while an answer was on its way hears of it from a toast only.
	const here = stillHere(() => document.id);
	const stored = $derived(storedDraft(document, lookup.fields));

	const same = (key: DraftKey, a: Draft, b: Draft) => sameIn(key, a, b, lookup.fields);
	/** Whether the person changed the field since the form held `since`. */
	const changed = (key: DraftKey, since: Draft) =>
		(unreadable[key] ?? false) || !same(key, draft, since);
	/** The field's value as the form holds it now, in the form of the API. */
	const current = (key: DraftKey) => draftValue(draft, key, lookup.fields);

	/** The form follows the document (and, for open fields, the model's suggestions): a field the
	 * person left alone takes the new value, one they changed keeps theirs. */
	function follow() {
		const next = startDraft(
			document,
			lookup,
			reviewing ? decisions : [],
			filing ? initialChoice(filing) : ''
		);
		const before = start?.id === document.id ? start : null;
		const kept = draftKeys(next).filter(
			(key) =>
				before !== null &&
				key in before.draft &&
				// Without the open check there is no choice of a space.
				(filing !== null || (key !== 'space' && key !== 'other_space')) &&
				changed(key, before.draft)
		);
		overtaken = kept.filter(
			(key) =>
				!same(key, draft, stored) &&
				(overtaken.includes(key) || (before !== null && !same(key, before.stored, stored)))
		);
		for (const key of draftKeys(next)) {
			// One that holds the same stays as it is written.
			const stays =
				kept.includes(key) || (before !== null && key in draft && same(key, draft, next));
			if (!stays) put(draft, key, next[key]);
		}
		// What is being saved keeps up with them: nobody typed what they hold now.
		const taken = Object.fromEntries(
			draftKeys(next)
				.filter((key) => !kept.includes(key))
				.map((key) => [key, next[key]])
		);
		if (sent) sent = { ...sent, ...taken };
		if (saving) saving = { ...saving, ...taken };
		// The topic belongs to the document's contact, not to the one the person chose.
		if (kept.includes('contact') && !kept.includes('topic')) chooseContact(draft.contact);
		start = { id: document.id, draft: next, stored };
	}

	/** What the document got meanwhile in a field the person changed (null: nothing any more);
	 * undefined while there is nothing to tell. */
	function meanwhile(key: DraftKey): ApiValue | string[] | null | undefined {
		if (!overtaken.includes(key) || same(key, draft, stored)) return undefined;
		const got = draftValue(stored, key, lookup.fields);
		return Array.isArray(got) && got.length === 0 ? null : got;
	}

	// The topics of the chosen contact, and only those, for everyone: a topic
	// is enabled at the contact in its dialog, or by creating one here. Another contact keeps the
	// topic only if it enables it, as the API does.
	const enabledTopics = $derived(
		lookup.contacts.find((entry) => entry.id === draft.contact)?.topic_ids ?? []
	);
	// The tags above those set: not offered.
	const tagsAbove = $derived(above(lookup.tags, draft.tags));
	const topicChoices = $derived(
		ofScope(lookup.tags, 'topic').filter(
			(option) => option.id === draft.topic || enabledTopics.includes(option.id)
		)
	);
	const enablesTopic = $derived(
		draft.topic !== '' && draft.contact !== '' && !enabledTopics.includes(draft.topic)
	);
	// Only a contact with topics has the field: it appears when such a
	// contact is chosen. A topic the document has stays in view.
	const showsTopic = $derived(enabledTopics.length > 0 || draft.topic !== '');
	const topicCheck = $derived(evidence.get('topic')?.check);
	// Lekto suggests a topic it did not set (a topic never waits): a card with the candidates.
	const topicAdvice = $derived(
		draft.topic === '' &&
			topicCheck !== undefined &&
			(topicCheck.value ?? null) === null &&
			(topicCheck.candidates?.length ?? 0) > 0
	);

	function chooseContact(value: string) {
		draft.contact = value;
		draft.topic = keptTopic(lookup.contacts, value, draft.topic);
	}

	$effect(() => {
		void stored;
		void lookup.contacts;
		void reviewing;
		void decisions;
		void filing;
		untrack(follow);
	});

	// Fields that fit the chosen type, and those the document has without fitting it.
	const fitting = $derived(fieldsFor(lookup.fields, draft.document_type || null));
	const chosenContact = $derived(lookup.contacts.find((entry) => entry.id === draft.contact));
	const chosenType = $derived(
		lookup.documentTypes.find((entry) => entry.id === draft.document_type)
	);
	const globalFields = $derived(fitting.filter((field) => field.document_type_ids === null));
	const typeFields = $derived(fitting.filter((field) => field.document_type_ids !== null));
	const otherFields = $derived(
		lookup.fields.filter(
			(field) => !fitting.includes(field) && document.fields[field.id] !== undefined
		)
	);
	const shown = $derived([...globalFields, ...typeFields, ...otherFields]);
	const typeName = $derived(chosenType?.name ?? null);
	/** A contact or type made from the search by who may create it, in its dialog with `name` filled in
	 * (the lists load again); null when the dialog closed without. Made from this document:
	 * the others waiting that proposed its name are judged again, this one is the reviewer's. */
	async function createMasterData(
		kind: 'contacts' | 'document-types',
		name: string
	): Promise<SearchOption | null> {
		const made = await masterDataDialogs.create(kind, name, { fromDocument: document.id });
		return made ? { value: made.id, label: made.name } : null;
	}

	// What the reviewer made from a name a signal proposed ("„…“ anlegen …" among the candidates):
	// its select and its card show it until the page's lookup, loaded again after the dialog saved,
	// holds it.
	let madeHere = $state<Record<'contacts' | 'document-types', SearchOption[]>>({
		contacts: [],
		'document-types': []
	});

	// What the selects offer; a name the signals proposed as new that is one of them by now is
	// that one in its card.
	const contactOptions = $derived(
		withMade<SearchOption>(
			lookup.contacts.map((entry) => ({
				value: entry.id,
				label: entry.name,
				keywords: entry.aliases?.join(' ')
			})),
			madeHere.contacts,
			(option) => option.value
		)
	);
	const typeOptions = $derived(
		withMade<SearchOption>(
			lookup.documentTypes.map((entry) => ({ value: entry.id, label: entry.name })),
			madeHere['document-types'],
			(option) => option.value
		)
	);

	/** Makes the contact or type a signal proposed by a name Lekto does not know yet, in its
	 * dialog with the name filled in, and takes it for the field, as a click on a candidate does. */
	async function createProposed(key: string, name: string) {
		const kind = key === 'contact' ? 'contacts' : 'document-types';
		const made = await createMasterData(kind, name);
		if (!made) return;
		madeHere = { ...madeHere, [kind]: [...madeHere[kind], made] };
		take(key, made.value);
	}

	/** What differs from the stored document, in the form of the API (null removes a value). */
	function buildPatch(): Patch {
		const next: Patch = {};
		const differs = (key: DraftKey) => !same(key, draft, stored);
		if (differs('title')) next.title = draft.title.trim();
		if (differs('document_date')) next.document_date = draft.document_date || null;
		if (differs('contact')) next.contact_id = draft.contact || null;
		const chosen = draft.topic || null;
		const kept = document.topic_id ?? null;
		if ('contact_id' in next) {
			// Another contact keeps the topic if it enables it and clears it otherwise (the API
			// does both): only the person's own choice is sent. Another topic; the stored one
			// cleared where the contact enables it; or the stored one chosen again where it
			// does not (the choice of who maintains contacts enables it there).
			const enabled = (id: string) => enabledTopics.includes(id);
			if (chosen !== null ? chosen !== kept || !enabled(chosen) : kept !== null && enabled(kept)) {
				next.topic_id = chosen;
			}
		} else if (chosen !== kept) next.topic_id = chosen;
		if (differs('document_type')) next.document_type_id = draft.document_type || null;
		if (differs('tags')) next.tag_ids = [...draft.tags];
		const custom: Record<string, ApiValue | null> = {};
		for (const field of shown) {
			const key = fieldKey(field.id);
			if (field.assignment !== 'template' && differs(key)) {
				custom[field.id] = current(key) as ApiValue | null;
			}
		}
		if (Object.keys(custom).length > 0) next.fields = custom;
		return next;
	}

	/**
	 * The confirmation: every change, and a decision for every open field (its value, or null
	 * for none). What becomes of the fields when the document type changes, the API decides.
	 */
	function buildConfirm(): Confirm {
		const changes = buildPatch();
		const custom = { ...changes.fields } as Record<string, ApiValue | null>;
		for (const check of decisions) {
			const id = fieldId(check.field);
			// A template field is Lekto's: the draft holds none of it, and none is sent.
			if (id !== null) {
				const key = fieldKey(id);
				if (key in draft) custom[id] = current(key) as ApiValue | null;
			} else if (isBasicField(check.field)) {
				Object.assign(changes, { [BASIC_FIELDS[check.field]]: current(check.field) });
			}
		}
		if (Object.keys(custom).length > 0) changes.fields = custom;
		const moving = hasSpace && spaceTarget !== '' && spaceTarget !== document.space_id;
		// The suggested space is accepted as the suggestion; every other field has its decision
		// in `changes` then.
		const accepting = moving && spaceTarget === spaceSuggestion;
		return {
			changes,
			accept_suggestions: accepting,
			...(moving && !accepting ? { space_id: spaceTarget } : {})
		};
	}

	const dirty = $derived(Object.keys(buildPatch()).length > 0);
	// What the person changed since the form started, not what differs from the stored
	// document; while it is saved, what they changed since.
	const edited = $derived.by(() => {
		const since = saving ?? (start?.id === document.id ? start.draft : null);
		return since !== null && draftKeys(since).some((key) => changed(key, since));
	});

	/** Saved or confirmed: the form starts from what it sent. What was typed since is the
	 * person's, and not saved. */
	function settle(from: Draft, result: Document | components['schemas']['DocumentOutOfReach']) {
		start = {
			id: document.id,
			draft: from,
			stored: outOfReach(result) ? stored : storedDraft(result, lookup.fields)
		};
		overtaken = [];
	}

	/** Whether the field shows its own error; what no field shows stands above the buttons. */
	const showsError = (key: string) =>
		key === 'title' || shown.some((field) => fieldKey(field.id) === key);

	function readProblem(error: unknown): void {
		if (error instanceof ApiError && error.problem?.open_fields) {
			fieldErrors = {};
			formError = m.review_open_fields({
				fields: error.problem.open_fields.map((field) => fieldLabel(field, lookup)).join(', ')
			});
			return;
		}
		({ fields: fieldErrors, line: formError } = formErrors(error, showsError, (name) => {
			const field = Object.entries(BASIC_FIELDS).find(([, property]) => property === name)?.[0];
			return fieldLabel(field ?? name, lookup);
		}));
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (busy || !editable || blocked) return;
		if (confirming) await confirm();
		else await dryRun();
	}

	// ⌘↵ presses the form's button, from a field too, while the form is shown (`lib/shortcuts.ts`).
	let formElement = $state<HTMLFormElement | null>(null);
	const keydown = pressOnKey(SHORTCUTS.documentConfirm, () =>
		formElement?.querySelector<HTMLElement>('button[type="submit"]')
	);

	/** Enter in a field confirms nothing: that takes the button or ⌘↵. */
	function holdEnter(event: KeyboardEvent) {
		if (confirming && isEnterInField(event)) event.preventDefault();
	}

	/** A green document under a review rules asked for: confirmed as it is. */
	async function confirmReview() {
		const still = here();
		busy = true;
		formError = null;
		try {
			await unwrap(
				api.POST('/api/v1/documents/{id}/confirm', {
					params: { path: { id: document.id } },
					body: { accept_suggestions: false }
				})
			);
			toast.success(m.review_confirmed());
			if (still()) onconfirmed(openNext ? next : null);
		} catch (error) {
			if (still()) readProblem(error);
			else reportError(error);
		} finally {
			busy = false;
		}
	}

	/** The same document put off to a later day; the dialog takes what the call throws. */
	async function putOff(day: string, note: string) {
		const still = here();
		await unwrap(
			api.POST('/api/v1/documents/{id}/resubmission/later', {
				params: { path: { id: document.id } },
				body: { day, note }
			})
		);
		toast.success(m.resubmission_later_done({ day: weekdayDate(day) }));
		if (still()) onconfirmed(openNext ? next : null);
	}

	async function confirm() {
		const still = here();
		busy = true;
		formError = null;
		saving = $state.snapshot(draft) as Draft;
		const enabling = session.may('manage:contacts') && enablesTopic;
		try {
			const body = buildConfirm();
			const target = body.accept_suggestions ? spaceSuggestion : (body.space_id ?? null);
			const result = await unwrap(
				api.POST('/api/v1/documents/{id}/confirm', {
					params: { path: { id: document.id } },
					body
				})
			);
			settle(saving, result);
			if (enabling) onenabled?.();
			// Handed over, or into a space the caller only reads, where it is not green yet.
			toast.success(
				outOfReach(result)
					? leftText(target, lookup, { id: session.user?.id })
					: m.review_confirmed()
			);
			if (still()) onconfirmed(openNext ? next : null);
		} catch (error) {
			if (still()) readProblem(error);
			else reportError(error);
		} finally {
			saving = null;
			busy = false;
		}
	}

	async function dryRun() {
		patch = buildPatch();
		if (Object.keys(patch).length === 0) return;
		sent = $state.snapshot(draft) as Draft;
		busy = true;
		try {
			preview = await unwrap(
				api.POST('/api/v1/documents/{id}/dry-run', {
					params: { path: { id: document.id } },
					body: patch
				})
			);
			fieldErrors = {};
			formError = null;
		} catch (error) {
			readProblem(error);
		} finally {
			busy = false;
		}
	}

	async function save() {
		const still = here();
		busy = true;
		saving = sent;
		const enabling = session.may('manage:contacts') && enablesTopic && 'topic_id' in patch;
		try {
			const result = await unwrap(
				api.PATCH('/api/v1/documents/{id}', {
					params: { path: { id: document.id } },
					body: patch
				})
			);
			preview = null;
			if (sent) settle(sent, result);
			if (enabling) onenabled?.();
			toast.success(m.document_saved());
			// The rules filed the document where the caller can no longer read it.
			const left = outOfReach(result);
			if (left) toast.info(leftText(null, lookup, { id: session.user?.id }));
			if (!still()) return;
			if (!left) onsaved(result);
			else if (onleave) onleave();
			else await goto(PAGES.documents);
		} catch (error) {
			preview = null;
			if (still()) readProblem(error);
			else reportError(error);
		} finally {
			saving = null;
			busy = false;
		}
	}

	async function retry() {
		const still = here();
		busy = true;
		try {
			await retryProcessing(document.id);
			toast.success(m.retry_started());
		} catch (error) {
			if (still()) formError = describeError(error);
			else reportError(error);
		} finally {
			busy = false;
		}
	}

	function reset() {
		fieldErrors = {};
		formError = null;
		start = null;
		follow();
		resets++;
	}

	// --- marks in the viewer ------------------------------------------------------------------

	const proposals = new DocumentProposals(
		() => document.id,
		() => editable
	);

	function applies(key: DraftKey): boolean {
		const found = evidence.get(key);
		// A template field has no input: it holds what is stored.
		const id = fieldId(key);
		const held = id !== null && !(key in draft) ? (document.fields[id] ?? null) : current(key);
		return found ? placesApply(found.check, held) : true;
	}

	const marking = new FieldMarks(
		(key) => (applies(key as DraftKey) ? (evidence.get(key)?.check ?? null) : null),
		(key) => fieldLabel(key, lookup)
	);
	$effect(() => onmarks(marking.marks));
	$effect(() => onquotes?.(marking.quotes));

	function focus(key: string | null) {
		marking.focused = key;
	}

	// A value the signals proposed, taken with a click on its card.
	function take(key: string, value: unknown) {
		if (key === 'contact') chooseContact(value as string);
		else put(draft, key as DraftKey, value as ReviewValue);
	}

	/** A field the chosen type requires (a global one by its own switch). */
	function required(field: FieldDefinition): boolean {
		return field.document_type_ids === null
			? field.required
			: draft.document_type !== '' &&
					field.required_document_type_ids.includes(draft.document_type);
	}

	function jump(key: string, place: Place) {
		marking.pin(key);
		onreveal(place);
	}

	const located = $derived([...evidence.values()].some((entry) => entry.check.locations?.length));
</script>

<UnsavedGuard dirty={edited} keeps={keepsForm} />

<svelte:window onkeydown={keydown} />

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<form
	bind:this={formElement}
	class={cn(cardVariants({ size: 'flush' }), 'flex h-full min-h-0 flex-col overflow-hidden')}
	onsubmit={submit}
	onkeydown={holdEnter}
	novalidate
	aria-label={m.edit_title()}
>
	<!-- The head only where it holds something: on a phone the pane has no switch. -->
	{#if end || (reviewing && undecided > 0)}
		<PaneHead {end}>
			{#if reviewing && undecided > 0}
				<Badge variant="yellow">
					<TriangleAlert aria-hidden="true" strokeWidth={2.2} />
					{undecided === 1
						? m.review_undecided_one()
						: m.review_undecided({ count: formatNumber(undecided) })}
				</Badge>
			{/if}
		</PaneHead>
	{/if}
	<div class="relative flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto bg-surface p-3.5">
		{#if reviewing}
			<Alert.Root variant="warning" role="status">
				<Alert.Title>{m.review_banner_title()}</Alert.Title>
				{#if located}<Alert.Description>
						{phone.current ? m.review_banner_hint_phone() : m.review_banner_hint()}
					</Alert.Description>{/if}
			</Alert.Root>
		{:else if located}
			<p class="px-1 text-sm text-muted-foreground">
				{phone.current ? m.review_banner_hint_phone() : m.review_banner_hint()}
			</p>
		{/if}

		{#if document.reviews.length > 0}
			<RuleReviews
				reviews={document.reviews}
				confirmable={editable && document.lane === 'green' && document.confirmable}
				resubmission={document.resubmission}
				{editable}
				held={dirty || blocked}
				{busy}
				onconfirm={() => void confirmReview()}
				onlater={putOff}
			/>
		{/if}

		{#if reviewing && failedNode && twin !== undefined}
			<TrashTwin
				documentId={document.id}
				title={document.title}
				twinId={twin}
				users={lookup.users}
				{editable}
				{onleave}
				{onreplaced}
			/>
		{:else if reviewing && failedNode}
			<Alert.Root variant="caution" role="status">
				<Alert.Title>{m.review_failed()}</Alert.Title>
				<Alert.Description class="flex flex-col items-start gap-3">
					{#if failedNode.reason}
						<p>{reasonsText(failedNode.reasons, failedNode.reason, labelled(lookup))}</p>
					{/if}
					<!-- Repeated only where the node left no fields to decide; those are decided. -->
					{#if editable && failedNode.fields.length === 0}
						<Button type="button" variant="outline" {busy} onclick={retry}>
							<RotateCcw aria-hidden="true" />
							{m.retry_node()}
						</Button>
					{/if}
				</Alert.Description>
			</Alert.Root>
		{/if}

		{#if reviewing}
			{#each nodeNotes as note (note.node)}
				<Alert.Root>
					<Alert.Description>
						<span class="font-medium text-foreground">{NODE_LABELS[note.node]()}:</span>
						{reasonsText(note.reasons, note.reason, labelled(lookup))}
					</Alert.Description>
				</Alert.Root>
			{/each}
			{#each ruleNotes as note (note.field)}
				<Alert.Root>
					<Alert.Description>
						<span class="font-medium text-foreground">{fieldLabel(note.field, lookup)}:</span>
						{reasonsText(note.reasons, note.reason, { field: (name) => fieldLabel(name, lookup) })}
						{#if typeof readAnew(note) === 'string'}
							<span class="text-muted-foreground">{m.review_read_anew()}:</span>
							{quoted(String(readAnew(note)))}
						{/if}
					</Alert.Description>
				</Alert.Root>
			{/each}
		{/if}

		<!-- What is to decide about the filing comes first; else it waits below
		     the fields. -->
		{#if filing}
			<FilingBox
				{document}
				{lookup}
				{viewer}
				{filing}
				bind:choice={draft.space}
				bind:other={draft.other_space}
				otherOptions={otherChoices}
				unseen={spaceUnseen}
				{editable}
			/>
		{/if}

		<FieldGroup
			id="group-basics"
			icon={FileText}
			title={m.group_basics()}
			hint={m.group_basics_hint()}
		>
			<FieldShell
				key="title"
				meanwhile={meanwhile('title')}
				label={m.field_title()}
				inputId="doc-title"
				{lookup}
				active={marking.focused === 'title'}
				onfocus={focus}
				onjump={jump}
			>
				<Input
					id="doc-title"
					bind:value={draft.title}
					disabled={!editable}
					aria-invalid={fieldErrors.title ? true : undefined}
					aria-describedby={fieldErrors.title ? 'doc-title-error' : undefined}
				/>
				{#if fieldErrors.title}<Field.Error id="doc-title-error">
						{fieldErrors.title}
					</Field.Error>{/if}
			</FieldShell>
			<FieldShell
				key="document_date"
				meanwhile={meanwhile('document_date')}
				label={m.field_date()}
				inputId="doc-date"
				evidence={evidence.get('document_date')}
				{lookup}
				review={reviewing}
				applies={applies('document_date')}
				active={marking.active('document_date')}
				onfocus={focus}
				onjump={jump}
			>
				{#key resets}
					<DateInput
						id="doc-date"
						label={m.field_date()}
						bind:value={draft.document_date}
						disabled={!editable}
						onunreadable={(is) => (unreadable.document_date = is)}
					/>
				{/key}
			</FieldShell>
			<FieldShell
				key="contact"
				meanwhile={meanwhile('contact')}
				label={m.field_contact()}
				inputId="doc-contact"
				evidence={evidence.get('contact')}
				{lookup}
				review={reviewing}
				applies={applies('contact')}
				active={marking.active('contact')}
				onfocus={focus}
				onjump={jump}
				onpick={take}
				oncreate={createsContacts ? createProposed : undefined}
				onpropose={proposesContacts ? (key, name) => proposals.proposeFor(key, name) : undefined}
				proposals={proposals.of('contact')}
				document={document.id}
				known={contactOptions}
				current={draft.contact || null}
			>
				<div class="flex min-w-0 items-center gap-2">
					{#if chosenContact}<ContactAvatar contact={chosenContact} size="md" />{/if}
					<SearchSelect
						id="doc-contact"
						title={m.picker_title_contact()}
						value={draft.contact}
						disabled={!editable}
						options={contactOptions}
						placeholder={m.value_unset()}
						noneLabel={m.value_unset()}
						searchLabel={createsContacts
							? m.picker_search_create()
							: proposesContacts
								? m.picker_search_propose()
								: m.assignment_search()}
						onchange={chooseContact}
						create={createsContacts
							? (name) => createMasterData('contacts', name)
							: proposesContacts
								? (name) => proposals.propose('contact', name)
								: undefined}
						proposes={proposesContacts}
					/>
				</div>
				<GroupChips tags={lookup.tags} ids={chosenContact?.group_ids ?? []} class="mt-1.5" />
				{#if factsChip}
					<Button variant="link" size="inline" href={factsHref} class="mt-1.5 w-fit">
						<ListChecks aria-hidden="true" />
						{factsChip}
					</Button>
				{/if}
			</FieldShell>
			{#if showsTopic}
				<FieldShell
					key="topic"
					meanwhile={meanwhile('topic')}
					label={m.field_topic()}
					inputId="doc-topic"
					evidence={evidence.get('topic')}
					{lookup}
					review={reviewing}
					advice={topicAdvice}
					quoted={false}
					applies={applies('topic')}
					active={marking.active('topic')}
					onfocus={focus}
					onjump={jump}
					onpick={take}
					current={draft.topic || null}
				>
					<!-- Who may create a topic does it here, too; saving enables it at the contact (who
					     maintains contacts). One the contact does not enable is offered to nobody. -->
					<TagPicker
						id="doc-topic"
						label={m.field_topic()}
						labelledby="doc-topic-label"
						title={m.picker_title_topic()}
						scope="topic"
						tags={lookup.tags}
						selected={draft.topic === '' ? [] : [draft.topic]}
						onchange={(next) => (draft.topic = next[0] ?? '')}
						offered={(tag) => topicChoices.some((choice) => choice.id === tag.id)}
						disabled={!editable ||
							draft.contact === '' ||
							(topicChoices.length === 0 && !session.may('manage:contacts'))}
						placeholder={draft.contact === '' ? m.topic_no_contact() : m.value_unset()}
						creating={draft.contact !== '' && session.may('manage:contacts')}
						single
					/>
					{#if enablesTopic && session.may('manage:contacts')}
						<p class="mt-1 text-xs text-muted-foreground">{m.topic_enables_hint()}</p>
					{/if}
				</FieldShell>
			{/if}
			<FieldShell
				key="document_type"
				meanwhile={meanwhile('document_type')}
				label={m.field_document_type()}
				inputId="doc-type"
				evidence={evidence.get('document_type')}
				{lookup}
				review={reviewing}
				applies={applies('document_type')}
				active={marking.active('document_type')}
				onfocus={focus}
				onjump={jump}
				onpick={take}
				oncreate={createsTypes ? createProposed : undefined}
				onpropose={proposesTypes ? (key, name) => proposals.proposeFor(key, name) : undefined}
				proposals={proposals.of('document_type')}
				document={document.id}
				known={typeOptions}
				current={draft.document_type || null}
			>
				<div class="flex min-w-0 items-center gap-2">
					{#if chosenType?.icon}
						<span class="grid size-8 shrink-0 place-items-center text-muted-foreground">
							<TypeIcon icon={chosenType.icon} class="size-5" />
						</span>
					{/if}
					<SearchSelect
						id="doc-type"
						title={m.picker_title_type()}
						bind:value={draft.document_type}
						disabled={!editable}
						options={typeOptions}
						placeholder={m.value_unset()}
						noneLabel={m.value_unset()}
						searchLabel={createsTypes
							? m.picker_search_create()
							: proposesTypes
								? m.picker_search_propose()
								: m.assignment_search()}
						create={createsTypes
							? (name) => createMasterData('document-types', name)
							: proposesTypes
								? (name) => proposals.propose('document_type', name)
								: undefined}
						proposes={proposesTypes}
					/>
				</div>
				<GroupChips tags={lookup.tags} ids={chosenType?.group_ids ?? []} class="mt-1.5" />
			</FieldShell>
			<FieldShell
				key="tags"
				meanwhile={meanwhile('tags')}
				label={m.field_tags()}
				inputId="doc-tags"
				evidence={evidence.get('tags')}
				{lookup}
				review={reviewing}
				applies={applies('tags')}
				active={marking.active('tags')}
				onfocus={focus}
				onjump={jump}
				proposals={proposals.of('tag')}
				document={document.id}
			>
				<!-- A tag set below another replaces it, as the API keeps them; tags above one set
				are not offered. -->
				<TagPicker
					id="doc-tags"
					label={m.field_tags()}
					labelledby="doc-tags-label"
					title={m.field_tags()}
					scope="document"
					tags={lookup.tags}
					selected={draft.tags}
					onchange={(next) => (draft.tags = normalise(lookup.tags, next))}
					offered={(tag) => !tagsAbove.has(tag.id)}
					disabled={!editable}
					onpropose={editable ? (name) => void proposals.propose('tag', name) : undefined}
				/>
			</FieldShell>
		</FieldGroup>

		{#snippet fieldShell(field: FieldDefinition)}
			{@const key = fieldKey(field.id)}
			{@const computed = field.assignment === 'template'}
			<FieldShell
				{key}
				meanwhile={meanwhile(key)}
				label={field.name}
				inputId="field-{field.id}"
				evidence={evidence.get(key)}
				{lookup}
				review={reviewing}
				applies={applies(key)}
				active={marking.active(key)}
				required={required(field)}
				byHand={field.assignment === 'manual'}
				{computed}
				hint={computed ? null : field.description}
				{field}
				onfocus={focus}
				onjump={jump}
			>
				{#if computed}
					<!-- Lekto computes it: locked, a click shows from what. -->
					<ComputedField
						{field}
						documentId={document.id}
						value={document.fields[field.id]}
						id="field-{field.id}"
						{lookup}
					/>
				{:else}
					{#key resets}
						<FieldValueInput
							{field}
							bind:value={draft[key]}
							id="field-{field.id}"
							disabled={!editable}
							error={fieldErrors[fieldKey(field.id)]}
							onunreadable={(cannotRead) => (unreadable[key] = cannotRead)}
						/>
					{/key}
				{/if}
			</FieldShell>
		{/snippet}

		{#if globalFields.length > 0}
			<FieldGroup
				id="group-global"
				icon={Globe}
				title={m.group_global()}
				hint={m.group_global_hint()}
			>
				{#each globalFields as field (field.id)}{@render fieldShell(field)}{/each}
			</FieldGroup>
		{/if}
		{#if typeFields.length > 0 && typeName}
			<FieldGroup
				id="group-type"
				icon={Layers}
				title={m.group_type({ type: typeName })}
				hint={m.group_type_hint({ type: typeName })}
			>
				{#each typeFields as field (field.id)}{@render fieldShell(field)}{/each}
			</FieldGroup>
		{/if}
		{#if otherFields.length > 0}
			<FieldGroup
				id="group-other"
				icon={Shapes}
				title={m.group_other()}
				hint={m.group_other_hint()}
			>
				{#each otherFields as field (field.id)}{@render fieldShell(field)}{/each}
			</FieldGroup>
		{/if}

		{#if !filing}
			<FilingBox
				{document}
				{lookup}
				{viewer}
				unseen={settledUnseen}
				{editable}
				{canMove}
				{onmove}
			/>
		{/if}
	</div>

	<div class="flex flex-col gap-2.5 border-t bg-card px-5 py-3.5">
		{#if formError}<Field.Error>{formError}</Field.Error>{/if}
		{#if !editable}
			<p class="text-sm text-muted-foreground">{m.edit_read_only()}</p>
		{:else if confirming}
			{#if next}
				<Choice bind:checked={openNext} class="text-muted-foreground">
					{m.review_next_document()}
				</Choice>
			{/if}
			{#if filingHint}
				<p
					class={cn(
						'flex items-start gap-2 text-sm',
						filingHint.tone === 'warning'
							? ['font-medium', TONE_TEXT.yellow]
							: 'text-muted-foreground'
					)}
					data-testid="filing-hint"
				>
					{#if filingHint.tone === 'warning'}
						<TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
					{/if}
					<span>{filingHint.text}</span>
				</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button type="button" variant="ghost" {busy} onclick={reset}>
					{m.review_reset()}
				</Button>
				<ShortcutTip shortcut={SHORTCUTS.documentConfirm} label={m.review_confirm()}>
					{#snippet children(props)}
						<Button
							{...props}
							type="submit"
							{busy}
							disabled={blocked || (filing !== null && spaceTarget === '')}
						>
							{m.review_confirm()}
						</Button>
					{/snippet}
				</ShortcutTip>
			</div>
		{:else}
			<p class="text-sm text-muted-foreground">{m.edit_hint()}</p>
			<div class="flex justify-end gap-2">
				<Button type="button" variant="ghost" {busy} disabled={!(dirty || blocked)} onclick={reset}>
					{m.edit_discard()}
				</Button>
				<ShortcutTip shortcut={SHORTCUTS.documentConfirm} label={m.edit_review()}>
					{#snippet children(props)}
						<Button {...props} type="submit" {busy} disabled={!dirty || blocked}>
							{m.edit_review()}
						</Button>
					{/snippet}
				</ShortcutTip>
			</div>
		{/if}
	</div>
</form>

{#if proposals.asked}
	<ProposeDialog
		bind:open={proposals.open}
		{...proposals.asked}
		document={document.id}
		onproposed={(proposal) => proposals.add(proposal)}
	/>
{/if}

<ChangeDialog
	bind:open={() => preview !== null, (open) => !open && (preview = null)}
	description={m.dryrun_hint()}
	submitLabel={m.edit_save()}
	action={save}
>
	{#if preview}<ChangePreview before={document} {preview} {lookup} />{/if}
</ChangeDialog>
