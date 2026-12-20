<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import FileText from '@lucide/svelte/icons/file-text';
	import Globe from '@lucide/svelte/icons/globe';
	import Layers from '@lucide/svelte/icons/layers';
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Shapes from '@lucide/svelte/icons/shapes';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import { onDestroy, onMount, untrack, type Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import { BASE } from '#lib/base.ts';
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
	import { pressOnKey } from '#lib/key-shortcut.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import {
		fieldEvidence,
		keepsForm,
		marksOf,
		placesApply,
		type Mark,
		type Place,
		type Review
	} from '#lib/document-view.ts';
	import { describeError, fieldErrors as fieldMessages } from '#lib/errors.ts';
	import TrashTwin from '#lib/components/document/TrashTwin.svelte';
	import { trashTwin } from '#lib/trash.ts';
	import { factsSummary } from '#lib/facts.ts';
	import {
		confirmHint,
		initialChoice,
		openFiling,
		openSpaceCheck,
		type Filing,
		type Viewer
	} from '#lib/filing.ts';
	import { sameValue, toApi, toInput, type ApiValue, type InputValue } from '#lib/fields.ts';
	import {
		fieldsFor,
		spaceOptions,
		type FieldDefinition,
		type Lookup,
		userLabel
	} from '#lib/masterdata.svelte.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { isAtWork } from '#lib/pipeline.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { events } from '#lib/events.svelte.ts';
	import { latest } from '#lib/latest.ts';
	import {
		documentProposals,
		kindOfField,
		type Proposal,
		type ProposalKind
	} from '#lib/proposals.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { labelled, reasonsText } from '#lib/reasons.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { withMade } from '#lib/picking.ts';
	import { quoted, formatNumber } from '#lib/i18n.ts';
	import { fieldId, initialValue, isRuleField, readAnew, type ReviewValue } from '#lib/review.ts';
	import { session } from '#lib/session.svelte.ts';
	import { suggestedSpace, unseenBy, unseenHere } from '#lib/space-suggestion.ts';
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

	let title = $state('');
	let date = $state('');
	let contact = $state('');
	let topic = $state('');
	let documentType = $state('');
	let tags = $state<string[]>([]);
	let values = $state<Record<string, InputValue>>({});
	// The filing chosen while the space check waits: a space, `other` for "Another space"
	// (then `otherSpace`), or empty for none yet.
	let spaceChoice = $state('');
	let otherSpace = $state('');
	let openNext = $state(true);
	let busy = $state(false);
	let preview = $state<Preview | null>(null);
	let patch = $state<Patch>({});
	let fieldErrors = $state<Record<string, string>>({});
	// Period fields whose text cannot be read (by field id); the form does not save or confirm
	// while there is one (`PeriodInput`).
	let unreadable = $state<Record<string, boolean>>({});
	const blocked = $derived(Object.values(unreadable).some(Boolean));
	let formError = $state<string | null>(null);

	const evidence = $derived(fieldEvidence(review));
	const openChecks = $derived(review ? review.open.flatMap((node) => node.fields) : []);
	const failedNode = $derived(review?.open.find((node) => node.outcome === 'failed') ?? null);
	// Held red because its file lies in the trash: the old one there (null: unseen).
	const twin = $derived(failedNode ? trashTwin(failedNode.reasons) : undefined);
	// Waiting in the inbox as the API sees it: yellow or red, not being processed, no node
	// still at work after a failure.
	const confirmable = $derived(
		(document.lane === 'yellow' || document.lane === 'red') &&
			['review', 'failed', 'completed'].includes(document.processing.status) &&
			!document.processing.nodes.some(isAtWork)
	);
	const reviewing = $derived(review !== null && review.open.length > 0 && confirmable);
	// The fields still to decide, counted in the head.
	const undecided = $derived([...evidence.values()].filter((entry) => entry.open).length);
	const decisions = $derived(openChecks.filter((check) => !isRuleField(check.field)));
	const ruleNotes = $derived(
		openChecks.filter((check) => check.field === 'review' || check.field === 'title')
	);
	// Uncertain nodes without a field of their own (no language model, nothing recognised).
	const nodeNotes = $derived(
		review?.open.filter((node) => node.outcome === 'uncertain' && node.fields.length === 0) ?? []
	);
	const hasSpace = $derived(reviewing && openChecks.some((check) => check.field === 'space'));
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
	const proposesTags = $derived(editable && !session.may('manage:tags_create'));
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
	const spaceTarget = $derived(spaceChoice === 'other' ? otherSpace : spaceChoice);
	// "Move" in the filing box: there is somewhere to move it (the head's button says the same).
	const canMove = $derived(moveTargets(lookup, session.user, document.space_id).length > 0);
	const filingHint = $derived(
		filing ? confirmHint(spaceTarget, document.space_id, lookup, viewer) : null
	);

	const snapshot = () =>
		JSON.stringify([
			title,
			date,
			contact,
			topic,
			documentType,
			tags,
			values,
			spaceChoice,
			otherSpace
		]);
	let baseline = $state.raw<{ id: string; form: string; reviewing: boolean } | null>(null);

	function assign(key: string, value: ReviewValue) {
		const id = fieldId(key);
		if (id !== null) {
			if (fieldOf(key)?.assignment !== 'template') values[id] = value as InputValue;
		} else if (key === 'contact') chooseContact(value as string);
		else if (key === 'topic') topic = value as string;
		else if (key === 'document_type') documentType = value as string;
		else if (key === 'document_date') date = value as string;
		else if (key === 'tags') tags = [...(value as string[])];
	}

	// The form starts from the stored state (and, for open fields, the model's suggestions),
	// and again after the document changed, unless the user has changed something meanwhile.
	function fromDocument() {
		title = document.title;
		date = document.document_date ?? '';
		contact = document.contact_id ?? '';
		topic = document.topic_id ?? '';
		documentType = document.document_type_id ?? '';
		tags = [...document.tag_ids];
		// A template field is Lekto's: the form shows it as stored and holds no value of it.
		values = Object.fromEntries(
			lookup.fields
				.filter((field) => field.assignment !== 'template')
				.map((field) => [field.id, toInput(field.data_type, document.fields[field.id])])
		);
		spaceChoice = '';
		otherSpace = '';
		if (reviewing) {
			for (const check of decisions)
				assign(check.field, initialValue(check, document, lookup.fields));
			if (filing) spaceChoice = initialChoice(filing);
		}
		baseline = { id: document.id, form: snapshot(), reviewing };
	}

	/** The field's value as the document stores it, in the form of the API. */
	function stored(key: string): ApiValue | string[] | null {
		const id = fieldId(key);
		if (id !== null) return document.fields[id] ?? null;
		if (key === 'contact') return document.contact_id;
		if (key === 'topic') return document.topic_id;
		if (key === 'document_type') return document.document_type_id;
		if (key === 'document_date') return document.document_date;
		if (key === 'tags') return document.tag_ids;
		return null;
	}

	// The topics of the chosen contact, and only those, for everyone: a topic
	// is enabled at the contact in its dialog, or by creating one here. Another contact keeps the
	// topic only if it enables it, as the API does.
	const enabledTopics = $derived(
		lookup.contacts.find((entry) => entry.id === contact)?.topic_ids ?? []
	);
	// The tags above those set: not offered.
	const tagsAbove = $derived(above(lookup.tags, tags));
	const topicChoices = $derived(
		ofScope(lookup.tags, 'topic').filter(
			(option) => option.id === topic || enabledTopics.includes(option.id)
		)
	);
	const enablesTopic = $derived(topic !== '' && contact !== '' && !enabledTopics.includes(topic));
	// Only a contact with topics has the field: it appears when such a
	// contact is chosen. A topic the document has stays in view.
	const showsTopic = $derived(enabledTopics.length > 0 || topic !== '');
	const topicCheck = $derived(evidence.get('topic')?.check);
	// Lekto suggests a topic it did not set (a topic never waits): a card with the candidates.
	const topicAdvice = $derived(
		topic === '' &&
			topicCheck !== undefined &&
			(topicCheck.value ?? null) === null &&
			(topicCheck.candidates?.length ?? 0) > 0
	);

	function chooseContact(value: string) {
		contact = value;
		const topics = lookup.contacts.find((entry) => entry.id === value)?.topic_ids ?? [];
		if (topic !== '' && !topics.includes(topic)) topic = '';
	}

	$effect(() => {
		void document;
		void lookup.fields;
		void reviewing;
		void decisions;
		void filing;
		untrack(() => {
			if (!edited) fromDocument();
			else if (reviewing && baseline && !baseline.reviewing) {
				// It came into the inbox while the user typed: their input stays, the open
				// fields they left alone take the suggestions.
				for (const check of decisions) {
					if (JSON.stringify(current(check.field)) === JSON.stringify(stored(check.field))) {
						assign(check.field, initialValue(check, document, lookup.fields));
					}
				}
				if (spaceChoice === '' && filing) spaceChoice = initialChoice(filing);
				baseline = { ...baseline, reviewing: true };
			}
		});
	});

	// Fields that fit the chosen type, and those the document has without fitting it.
	const fitting = $derived(fieldsFor(lookup.fields, documentType || null));
	const chosenContact = $derived(lookup.contacts.find((entry) => entry.id === contact));
	const chosenType = $derived(lookup.documentTypes.find((entry) => entry.id === documentType));
	const globalFields = $derived(fitting.filter((field) => field.document_type_ids === null));
	const typeFields = $derived(fitting.filter((field) => field.document_type_ids !== null));
	const otherFields = $derived(
		lookup.fields.filter(
			(field) => !fitting.includes(field) && document.fields[field.id] !== undefined
		)
	);
	const shown = $derived([...globalFields, ...typeFields, ...otherFields]);
	const typeName = $derived(
		lookup.documentTypes.find((entry) => entry.id === documentType)?.name ?? null
	);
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
			madeHere.contacts
		)
	);
	const typeOptions = $derived(
		withMade<SearchOption>(
			lookup.documentTypes.map((entry) => ({ value: entry.id, label: entry.name })),
			madeHere['document-types']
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
		if (title.trim() !== document.title) next.title = title.trim();
		if ((date || null) !== document.document_date) next.document_date = date || null;
		if ((contact || null) !== document.contact_id) next.contact_id = contact || null;
		const chosen = topic || null;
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
		if ((documentType || null) !== document.document_type_id) {
			next.document_type_id = documentType || null;
		}
		if (JSON.stringify([...tags].sort()) !== JSON.stringify([...document.tag_ids].sort())) {
			next.tag_ids = [...tags];
		}
		const changed: Record<string, ApiValue | null> = {};
		for (const field of shown) {
			if (field.assignment === 'template') continue;
			const value = toApi(field.data_type, values[field.id]);
			if (!sameValue(value, document.fields[field.id])) changed[field.id] = value;
		}
		if (Object.keys(changed).length > 0) next.fields = changed;
		return next;
	}

	/**
	 * The confirmation: every change, and a decision for every open field (its value, or null
	 * for none). After a corrected document type the fields of the new type are extracted
	 * again, so their open values are not sent.
	 */
	function buildConfirm(): Confirm {
		const changes = buildPatch();
		const typeChanged = 'document_type_id' in changes;
		const fields: Record<string, ApiValue | null> = { ...(changes.fields ?? {}) } as Record<
			string,
			ApiValue | null
		>;
		for (const check of decisions) {
			const id = fieldId(check.field);
			if (id !== null) {
				const field = lookup.fields.find((entry) => entry.id === id);
				// Extracted again for the new type: not sent. A field set by hand is never
				// extracted: what the owner entered is sent.
				// A template field is Lekto's: never sent.
				if (field?.assignment === 'template') delete fields[id];
				else if (typeChanged && field?.assignment !== 'manual') delete fields[id];
				else if (field) fields[id] = toApi(field.data_type, values[id]);
			} else if (check.field === 'contact') changes.contact_id = contact || null;
			else if (check.field === 'topic') changes.topic_id = topic || null;
			else if (check.field === 'document_type') changes.document_type_id = documentType || null;
			else if (check.field === 'document_date') changes.document_date = date || null;
			else if (check.field === 'tags') changes.tag_ids = [...tags];
		}
		if (Object.keys(fields).length > 0) changes.fields = fields;
		else delete changes.fields;
		const moving = hasSpace && spaceTarget !== '' && spaceTarget !== document.space_id;
		// The suggested space is accepted as the suggestion; every other field has its decision
		// in `changes` then. After a corrected type the fields are extracted again and have none:
		// the space goes by name.
		const accepting = moving && spaceTarget === spaceSuggestion && !typeChanged;
		return {
			changes,
			accept_suggestions: accepting,
			resume_at: typeChanged ? 'fields' : 'apply_rules',
			...(moving && !accepting ? { space_id: spaceTarget } : {})
		};
	}

	const dirty = $derived(Object.keys(buildPatch()).length > 0);
	// What the person changed since the form started, not what differs from the stored
	// document.
	const edited = $derived(
		baseline !== null && baseline.id === document.id && snapshot() !== baseline.form
	);
	// Confirmed: what follows (a reload, the next document) asks nothing.
	let settled = $state(false);

	function readProblem(error: unknown): void {
		fieldErrors = fieldMessages(error);
		if (error instanceof ApiError && error.problem?.open_fields) {
			formError = m.review_open_fields({
				fields: error.problem.open_fields.map((field) => fieldLabel(field, lookup)).join(', ')
			});
		} else formError = Object.keys(fieldErrors).length === 0 ? describeError(error) : null;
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

	/** A green document under a review rules asked for: confirmed as it is. */
	async function confirmReview() {
		busy = true;
		formError = null;
		try {
			await unwrap(
				api.POST('/api/v1/documents/{id}/confirm', {
					params: { path: { id: document.id } },
					body: { accept_suggestions: false, resume_at: 'apply_rules' }
				})
			);
			baseline = null;
			settled = true;
			toast.success(m.review_confirmed());
			onconfirmed(openNext ? next : null);
		} catch (error) {
			readProblem(error);
		} finally {
			busy = false;
		}
	}

	async function confirm() {
		busy = true;
		formError = null;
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
			baseline = null;
			settled = true;
			if (enabling) onenabled?.();
			// The answer says `access: null` when the caller cannot read the document any more.
			const away =
				typeof result === 'object' &&
				result !== null &&
				'access' in result &&
				(result as { access: unknown }).access === null;
			if (!away) toast.success(m.review_confirmed());
			else {
				// Handed over, or into a space the caller only reads, where it is not green yet.
				const receiver = (lookup?.users ?? []).find(
					(other) => other.personal_space_id === target && other.id !== session.user?.id
				);
				toast.success(
					receiver ? m.move_handed_over({ name: userLabel(receiver) }) : m.document_moved_away()
				);
			}
			onconfirmed(openNext ? next : null);
		} catch (error) {
			readProblem(error);
		} finally {
			busy = false;
		}
	}

	async function dryRun() {
		patch = buildPatch();
		if (Object.keys(patch).length === 0) return;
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
		busy = true;
		const enabling = session.may('manage:contacts') && enablesTopic && 'topic_id' in patch;
		try {
			const result = await unwrap(
				api.PATCH('/api/v1/documents/{id}', {
					params: { path: { id: document.id } },
					body: patch
				})
			);
			preview = null;
			baseline = null;
			settled = true;
			if (enabling) onenabled?.();
			toast.success(m.document_saved());
			if ('title' in result) onsaved(result);
			else {
				// The rules filed the document where the caller can no longer read it.
				toast.info(m.document_moved_away());
				if (onleave) onleave();
				else await goto(`${BASE}/documents`);
			}
		} catch (error) {
			preview = null;
			readProblem(error);
		} finally {
			busy = false;
		}
	}

	async function retry() {
		busy = true;
		try {
			await retryProcessing(document.id);
			toast.success(m.retry_started());
		} catch (error) {
			formError = describeError(error);
		} finally {
			busy = false;
		}
	}

	function reset() {
		fieldErrors = {};
		formError = null;
		fromDocument();
	}

	// --- marks in the viewer ------------------------------------------------------------------

	let focused = $state<string | null>(null);
	let pinned = $state<string | null>(null);
	let unpin: ReturnType<typeof setTimeout> | undefined;
	onDestroy(() => clearTimeout(unpin));

	// The names proposed for this document, for who edits it: again when it is another, when one
	// of them changed and after a break of the stream. One created meanwhile is master data the
	// page loads again.
	let proposals = $state<Proposal[]>([]);
	const newestProposals = latest();
	async function loadProposals(id: string) {
		if (!editable) return;
		const current = newestProposals();
		try {
			const found = await documentProposals(id);
			if (id !== document.id || !current()) return;
			const done = (item: Proposal) =>
				item.status === 'done' &&
				proposals.some((before) => before.id === item.id && before.status !== 'done');
			const made = found.some(done);
			proposals = found;
			if (made) masterDataDialogs.saved();
		} catch {
			// What is proposed only shows; the form works without it.
		}
	}
	$effect(() => {
		const id = document.id;
		void events.generation;
		untrack(() => void loadProposals(id));
	});
	onMount(() => events.on('proposal.changed', () => void loadProposals(document.id)));
	const proposalsOf = (kind: ProposalKind) => proposals.filter((item) => item.kind === kind);

	// "„…“ vorschlagen …": its dialog with the name filled in; what it proposes stands at the
	// field at once. A search that proposed gets nothing to choose (null) once it closes.
	let proposing = $state<{ kind: ProposalKind; name: string } | null>(null);
	let proposeOpen = $state(false);
	let proposeClosed: (() => void) | null = null;
	function proposeNamed(kind: ProposalKind, name: string): Promise<null> {
		proposeClosed?.();
		proposing = { kind, name };
		proposeOpen = true;
		return new Promise((resolve) => (proposeClosed = () => resolve(null)));
	}
	$effect(() => {
		if (proposeOpen) return;
		untrack(() => {
			proposeClosed?.();
			proposeClosed = null;
		});
	});
	function proposeFor(key: string, name: string) {
		const kind = kindOfField(key);
		if (kind) void proposeNamed(kind, name);
	}
	function proposed(proposal: Proposal) {
		proposals = [...proposals.filter((item) => item.id !== proposal.id), proposal];
	}

	function fieldOf(key: string): FieldDefinition | undefined {
		const id = fieldId(key);
		return id === null ? undefined : lookup.fields.find((field) => field.id === id);
	}

	/** The field's value as the form holds it now, in the form of the API. */
	function current(key: string): ApiValue | string[] | null {
		const field = fieldOf(key);
		if (field?.assignment === 'template') return stored(key);
		if (field) return toApi(field.data_type, values[field.id]);
		if (key === 'contact') return contact || null;
		if (key === 'topic') return topic || null;
		if (key === 'document_type') return documentType || null;
		if (key === 'document_date') return date || null;
		if (key === 'tags') return tags;
		return null;
	}

	function applies(key: string): boolean {
		const found = evidence.get(key);
		return found ? placesApply(found.check, current(key)) : true;
	}

	// The fields marked: hovered or focused, and the one jumped to; their quotes while they
	// still belong to the value.
	const marked = $derived(
		[...new Set([focused, pinned])].flatMap((key) => {
			const found = key === null ? undefined : evidence.get(key);
			return key !== null && found && applies(key) ? [{ key, check: found.check }] : [];
		})
	);
	const marks = $derived(
		marked.flatMap(({ key, check }) =>
			marksOf(key, fieldLabel(key, lookup), check, { pinned: key === pinned })
		)
	);
	const quotes = $derived(
		marked.map(({ check }) => check.evidence?.trim() ?? '').filter((quote) => quote !== '')
	);
	$effect(() => onmarks(marks));
	$effect(() => onquotes?.(quotes));

	function focus(key: string | null) {
		focused = key;
	}

	// A value the signals proposed, taken with a click on its card.
	function take(key: string, value: unknown) {
		assign(key, value as ReviewValue);
	}

	/** A field the chosen type requires (a global one by its own switch). */
	function required(field: FieldDefinition): boolean {
		return field.document_type_ids === null
			? field.required
			: documentType !== '' && field.required_document_type_ids.includes(documentType);
	}

	// On a phone the pages take the place of the form: the mark stays until the next jump.
	function jump(key: string, place: Place) {
		pinned = key;
		clearTimeout(unpin);
		if (!phone.current) unpin = setTimeout(() => (pinned = null), 2500);
		onreveal(place);
	}

	const located = $derived([...evidence.values()].some((entry) => entry.check.locations?.length));
</script>

<UnsavedGuard dirty={edited && !busy && !settled} keeps={keepsForm} />

<svelte:window onkeydown={keydown} />

<form
	bind:this={formElement}
	class={cn(cardVariants({ size: 'flush' }), 'flex h-full min-h-0 flex-col overflow-hidden')}
	onsubmit={submit}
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
				documentId={document.id}
				reviews={document.reviews}
				confirmable={editable && document.lane === 'green'}
				resubmission={document.resubmission}
				{editable}
				held={dirty}
				{busy}
				onconfirm={() => void confirmReview()}
				onlater={() => onconfirmed(openNext ? next : null)}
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
				<Alert.Root role="note">
					<Alert.Description>
						<span class="font-medium text-foreground">{NODE_LABELS[note.node]()}:</span>
						{reasonsText(note.reasons, note.reason, labelled(lookup))}
					</Alert.Description>
				</Alert.Root>
			{/each}
			{#each ruleNotes as note (note.field)}
				<Alert.Root role="note">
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
				bind:choice={spaceChoice}
				bind:other={otherSpace}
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
				label={m.field_title()}
				inputId="doc-title"
				{lookup}
				active={focused === 'title'}
				onfocus={focus}
				onjump={jump}
			>
				<Input
					id="doc-title"
					bind:value={title}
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
				label={m.field_date()}
				inputId="doc-date"
				evidence={evidence.get('document_date')}
				{lookup}
				review={reviewing}
				applies={applies('document_date')}
				active={focused === 'document_date' || pinned === 'document_date'}
				onfocus={focus}
				onjump={jump}
			>
				<DateInput id="doc-date" label={m.field_date()} bind:value={date} disabled={!editable} />
			</FieldShell>
			<FieldShell
				key="contact"
				label={m.field_contact()}
				inputId="doc-contact"
				evidence={evidence.get('contact')}
				{lookup}
				review={reviewing}
				applies={applies('contact')}
				active={focused === 'contact' || pinned === 'contact'}
				onfocus={focus}
				onjump={jump}
				onpick={take}
				oncreate={createsContacts ? createProposed : undefined}
				onpropose={proposesContacts ? proposeFor : undefined}
				proposals={proposalsOf('contact')}
				document={document.id}
				known={contactOptions}
				current={contact || null}
			>
				<div class="flex min-w-0 items-center gap-2">
					{#if chosenContact}<ContactAvatar contact={chosenContact} size="md" />{/if}
					<SearchSelect
						id="doc-contact"
						title={m.picker_title_contact()}
						value={contact}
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
								? (name) => proposeNamed('contact', name)
								: undefined}
						proposes={proposesContacts}
					/>
				</div>
				<GroupChips
					tags={lookup.tags}
					ids={lookup.contacts.find((entry) => entry.id === contact)?.group_ids ?? []}
					class="mt-1.5"
				/>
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
					label={m.field_topic()}
					inputId="doc-topic"
					evidence={evidence.get('topic')}
					{lookup}
					review={reviewing}
					advice={topicAdvice}
					quoted={false}
					applies={applies('topic')}
					active={focused === 'topic' || pinned === 'topic'}
					onfocus={focus}
					onjump={jump}
					onpick={take}
					current={topic || null}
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
						selected={topic === '' ? [] : [topic]}
						onchange={(next) => (topic = next[0] ?? '')}
						offered={(tag) => topicChoices.some((choice) => choice.id === tag.id)}
						disabled={!editable ||
							contact === '' ||
							(topicChoices.length === 0 && !session.may('manage:contacts'))}
						placeholder={contact === '' ? m.topic_no_contact() : m.value_unset()}
						creating={contact !== '' && session.may('manage:contacts')}
						single
					/>
					{#if enablesTopic && session.may('manage:contacts')}
						<p class="mt-1 text-xs text-muted-foreground">{m.topic_enables_hint()}</p>
					{/if}
				</FieldShell>
			{/if}
			<FieldShell
				key="document_type"
				label={m.field_document_type()}
				inputId="doc-type"
				evidence={evidence.get('document_type')}
				{lookup}
				review={reviewing}
				applies={applies('document_type')}
				active={focused === 'document_type' || pinned === 'document_type'}
				onfocus={focus}
				onjump={jump}
				onpick={take}
				oncreate={createsTypes ? createProposed : undefined}
				onpropose={proposesTypes ? proposeFor : undefined}
				proposals={proposalsOf('document_type')}
				document={document.id}
				known={typeOptions}
				current={documentType || null}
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
						bind:value={documentType}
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
								? (name) => proposeNamed('document_type', name)
								: undefined}
						proposes={proposesTypes}
					/>
				</div>
				<GroupChips
					tags={lookup.tags}
					ids={lookup.documentTypes.find((entry) => entry.id === documentType)?.group_ids ?? []}
					class="mt-1.5"
				/>
			</FieldShell>
			<FieldShell
				key="tags"
				label={m.field_tags()}
				inputId="doc-tags"
				evidence={evidence.get('tags')}
				{lookup}
				review={reviewing}
				applies={applies('tags')}
				active={focused === 'tags' || pinned === 'tags'}
				onfocus={focus}
				onjump={jump}
				proposals={proposalsOf('tag')}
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
					selected={tags}
					onchange={(next) => (tags = normalise(lookup.tags, next))}
					offered={(tag) => !tagsAbove.has(tag.id)}
					disabled={!editable}
					onpropose={proposesTags ? (name) => void proposeNamed('tag', name) : undefined}
				/>
			</FieldShell>
		</FieldGroup>

		{#snippet fieldShell(field: FieldDefinition)}
			{@const key = `field:${field.id}`}
			{@const computed = field.assignment === 'template'}
			<FieldShell
				{key}
				label={field.name}
				inputId="field-{field.id}"
				evidence={evidence.get(key)}
				{lookup}
				review={reviewing}
				applies={applies(key)}
				active={focused === key || pinned === key}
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
					<FieldValueInput
						{field}
						bind:value={values[field.id]}
						id="field-{field.id}"
						disabled={!editable}
						error={fieldErrors[`field:${field.id}`]}
						onunreadable={(cannotRead) => (unreadable[field.id] = cannotRead)}
					/>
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

		{#if reviewing && decisions.length === 0 && !failedNode && ruleNotes.length === 0 && nodeNotes.length === 0 && !hasSpace}
			<EmptyNote size="line" class="px-1">{m.review_nothing_open()}</EmptyNote>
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
							? 'font-medium text-lane-yellow-foreground'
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
				<Button type="button" variant="ghost" disabled={!dirty || busy} onclick={reset}>
					{m.edit_discard()}
				</Button>
				<ShortcutTip shortcut={SHORTCUTS.documentConfirm} label={m.edit_review()}>
					{#snippet children(props)}
						<Button {...props} type="submit" disabled={!dirty || busy || blocked}>
							{m.edit_review()}
						</Button>
					{/snippet}
				</ShortcutTip>
			</div>
		{/if}
	</div>
</form>

{#if proposing}
	<ProposeDialog
		bind:open={proposeOpen}
		kind={proposing.kind}
		name={proposing.name}
		document={document.id}
		onproposed={proposed}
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
