/**
 * The dialogs that add and change master data, opened from anywhere: one host in the app's
 * layout shows them (`MasterDataDialogHost`). Lists watch `changed` and load again. A picker
 * makes a contact, type or tag in a dialog over the page or the dialog it is in (`create`),
 * the name it searched for filled in, and gets back what was made; these dialogs stack (a
 * contact made from a document may make a group of its own).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-masterdata.md`.
 */
import type { FieldDefinition, Tag, TagScope } from '#lib/masterdata.svelte.ts';
import { kindOfScope, type Item, type SimpleKind } from '#lib/masterdata-api.ts';
import { onChange } from '#lib/watch.svelte.ts';

/** `any-tag`: a new tag whose kind is chosen in the dialog first. */
export type MasterDataKind = SimpleKind | 'fields' | 'any-tag';

export interface MasterDataRequest {
	kind: MasterDataKind;
	/** The item to change, or its id (it is loaded; a contact always is); null adds one. */
	item: Item | FieldDefinition | string | null;
	/** Opened from this rule (the rule of a type's title pattern): no link back to it. */
	fromRule: string | null;
}

/** Something to make with its details over the page or dialog a picker is in: of `kind`,
 * named `name` for a start, from the document `fromDocument` (its review) or the proposal
 * `fromProposal`, if any; `resolve` gets what was made, or null. */
export interface CreateRequest {
	kind: SimpleKind;
	name: string;
	fromDocument: string | null;
	fromProposal: string | null;
	resolve: (item: Item | null) => void;
}

class MasterDataDialogs {
	request = $state<MasterDataRequest | null>(null);
	/** The dialogs that make something for a picker, the last on top. */
	nested = $state.raw<CreateRequest[]>([]);
	/** Counts saves, and saves refused because the item changed meanwhile; a list that shows
	 * master data loads again when it changes. */
	changed = $state(0);
	/** The id of the item deleted last: a list that has it takes it out at once (`onDeleted`),
	 * while it loads again. */
	gone = $state<string | null>(null);

	open(
		kind: MasterDataKind,
		item: Item | FieldDefinition | string | null = null,
		options: { fromRule?: string } = {}
	) {
		this.request = { kind, item, fromRule: options.fromRule ?? null };
	}

	close() {
		this.request = null;
	}

	saved() {
		this.changed += 1;
	}

	deleted(id: string) {
		this.gone = id;
		this.saved();
	}

	/** Run `take` for each item deleted in a dialog. Call it while a component is set up. */
	onDeleted(take: (id: string) => void) {
		onChange(
			() => this.gone,
			(id) => {
				if (id !== null) take(id);
			}
		);
	}

	/** A dialog of `kind` over the current one, the name filled in: what it made, or null
	 * once it closes without. Made from a document's review (`fromDocument`), the documents
	 * waiting that proposed its name are judged again, all but that one, which its reviewer
	 * decides. Made from a proposal (`fromProposal`), it is done, and Lekto sets what was made in
	 * the proposal's documents. */
	create(
		kind: SimpleKind,
		name: string,
		options: { fromDocument?: string; fromProposal?: string } = {}
	): Promise<Item | null> {
		return new Promise((resolve) => {
			const fromDocument = options.fromDocument ?? null;
			const fromProposal = options.fromProposal ?? null;
			this.nested = [
				...this.nested,
				{ kind, name: name.trim(), fromDocument, fromProposal, resolve }
			];
		});
	}

	/** The tag dialog of `scope` over the current one (`create`). */
	createTag(scope: TagScope, name: string): Promise<Tag | null> {
		return this.create(kindOfScope(scope), name) as Promise<Tag | null>;
	}

	/** The dialog of `request` (the one on top) closed: with what it made, or without (null). */
	finish(item: Item | null, request: CreateRequest | undefined = this.nested.at(-1)) {
		if (!request || !this.nested.includes(request)) return;
		this.nested = this.nested.filter((entry) => entry !== request);
		request.resolve(item);
	}

	/** Every dialog that makes something closed, without (tests start afresh). */
	finishAll() {
		while (this.nested.length > 0) this.finish(null);
	}
}

export const masterDataDialogs = new MasterDataDialogs();
