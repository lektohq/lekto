/**
 * The names proposed for master data in one document (`proposals.ts`), for who edits it: read
 * again when it is another document, when one of them changed and after a break of the stream, and
 * the dialog that proposes one more.
 */
import { onMount, untrack } from 'svelte';
import { events } from '#lib/events.svelte.ts';
import { latest } from '#lib/latest.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import {
	documentProposals,
	kindOfField,
	type Proposal,
	type ProposalKind
} from '#lib/proposals.ts';

export class DocumentProposals {
	items = $state<Proposal[]>([]);
	/** What the dialog proposes, while it was opened for a name. */
	asked = $state<{ kind: ProposalKind; name: string } | null>(null);
	open = $state(false);

	#begin = latest();
	#closed: (() => void) | null = null;
	#document: () => string;
	#editable: () => boolean;

	/** Created while its component is. `document`: the id of the one shown; `editable`: whether
	 * the caller edits it, else nothing is read. */
	constructor(document: () => string, editable: () => boolean) {
		this.#document = document;
		this.#editable = editable;
		$effect(() => {
			const id = this.#document();
			void events.generation;
			untrack(() => void this.#load(id));
		});
		onMount(() => events.on('proposal.changed', () => void this.#load(this.#document())));
		$effect(() => {
			if (this.open) return;
			untrack(() => this.#settle());
		});
	}

	of(kind: ProposalKind): Proposal[] {
		return this.items.filter((item) => item.kind === kind);
	}

	/** "„…“ vorschlagen …": the dialog with the name filled in. A search that proposed gets
	 * nothing to choose (null) once it closes. */
	propose(kind: ProposalKind, name: string): Promise<null> {
		this.#settle();
		this.asked = { kind, name };
		this.open = true;
		return new Promise((resolve) => (this.#closed = () => resolve(null)));
	}

	/** The same for a field of the document, where its kind can be proposed. */
	proposeFor(field: string, name: string): void {
		const kind = kindOfField(field);
		if (kind) void this.propose(kind, name);
	}

	/** What was proposed stands at its field at once. */
	add(proposal: Proposal): void {
		this.items = [...this.items.filter((item) => item.id !== proposal.id), proposal];
	}

	#settle(): void {
		this.#closed?.();
		this.#closed = null;
	}

	async #load(id: string): Promise<void> {
		if (!this.#editable()) return;
		const current = this.#begin();
		try {
			const found = await documentProposals(id);
			if (id !== this.#document() || !current()) return;
			// One created meanwhile is master data the page loads again.
			const made = found.some(
				(item) =>
					item.status === 'done' &&
					this.items.some((before) => before.id === item.id && before.status !== 'done')
			);
			this.items = found;
			if (made) masterDataDialogs.saved();
		} catch {
			// What is proposed only shows; the form works without it.
		}
	}
}
