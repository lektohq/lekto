/**
 * What the editors of every rule share, a document's and a mail's, new or changed: the form is
 * checked before it goes to the API, its problems stand by their keys (`errors`) and as one
 * line above the buttons (`general`), and a save the API refused puts its problems there too,
 * each next to the block it names. Who went on before the answer came is told by a toast alone.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-rules.md`.
 */
import { toast } from 'svelte-sonner';
import { reportError } from '#lib/errors.ts';
import type { FieldDefinition, Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { problemText } from '#lib/rules/describe.ts';
import { saveErrors, type DateFault, type SaveErrors } from '#lib/rules/errors.ts';
import { validate, type RuleModel } from '#lib/rules/model.ts';

export class RuleForm {
	/** The problems by key, as `validate` and `saveErrors` give them. */
	errors = $state<Record<string, string>>({});
	/** What belongs to no block. */
	general = $state<string | null>(null);
	/** What the problem at `date` is about, as it arose (not as the date is now). */
	dateFault = $state<DateFault>('field');
	/** The kind of what the API did not find (`user`), at the blocks that name it. */
	missing = $state<string | null>(null);
	/** While a save is on its way. */
	busy = $state(false);
	#here: () => () => boolean;

	/** `here` tells whether the person is still at the form as an answer comes (`stillHere`). */
	constructor(here: () => () => boolean) {
		this.#here = here;
	}

	/** Whether the form holds: `problems` in words, by key; any are shown. */
	show(problems: Record<string, string>): boolean {
		this.errors = problems;
		this.missing = null;
		this.general = Object.keys(problems).length > 0 ? m.rule_form_invalid() : null;
		return this.general === null;
	}

	/** Whether `model` holds; else its problems are shown. */
	check(model: RuleModel, fields: readonly FieldDefinition[]): boolean {
		const found = validate(model, fields);
		this.dateFault = found.date?.code === 'shift' ? 'shift' : 'field';
		return this.show(
			Object.fromEntries(Object.entries(found).map(([key, entry]) => [key, problemText(entry)]))
		);
	}

	/** Save through `save`: what it returns (with a toast), or null with the API's problems
	 * shown beside the blocks of `model`; `lookup` tells a refused person deactivated from gone.
	 * Null also once the person went on: nothing leads them to what was saved. */
	save<T>(
		model: RuleModel,
		save: () => Promise<T>,
		lookup?: Pick<Lookup, 'users' | 'spaces'>
	): Promise<T | null> {
		return this.saveAt(save, (error) => saveErrors(error, model, lookup));
	}

	/** The same for any kind of rule: `placed` says where the API's problems belong. */
	async saveAt<T>(
		save: () => Promise<T>,
		placed: (error: unknown) => SaveErrors
	): Promise<T | null> {
		const still = this.#here();
		this.busy = true;
		try {
			const saved = await save();
			toast.success(m.rule_saved());
			return still() ? saved : null;
		} catch (error) {
			if (!still()) {
				reportError(error);
				return null;
			}
			const { byKey, general, dateFault, missing } = placed(error);
			this.errors = byKey;
			this.dateFault = dateFault ?? 'field';
			this.missing = missing ?? null;
			this.general = general ?? (Object.keys(byKey).length > 0 ? m.rule_form_invalid() : null);
			return null;
		} finally {
			this.busy = false;
		}
	}
}
