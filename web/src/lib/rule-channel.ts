/**
 * What a kind of intake channel gives the pages of its rules, a mail rule's
 * (`#lib/mail-rule-channel.ts`) and a folder rule's (`#lib/folder-rule-channel.ts`): where the
 * rules stand in the UI and in the API, the master data they load, their form and its check,
 * how a rule reads, and the words of the kind. The pages themselves stand once
 * (`ChannelRulePage`, `ChannelRuleView`).
 */
import type { Component } from 'svelte';
import type { Space, UserName } from '#lib/masterdata.svelte.ts';
import type { Places } from '#lib/rules/errors.ts';
import type { TreeCondition, TreeGroup } from '#lib/rules/tree.ts';

/** What every rule of a channel has. */
export interface ChannelRule {
	id: string;
	name: string;
	enabled: boolean;
	priority: number;
}

/** What the pages of every channel's rules load besides the rule. */
export interface ChannelLookup {
	users: UserName[];
	spaces: Space[];
}

/** What the editor of every channel's rules is given; the channel adds its own (`formProps`). */
export interface ChannelFormProps<F> {
	form: F;
	users: UserName[];
	spaces: Space[];
	errors?: Record<string, string>;
	busy?: boolean;
	error?: string | null;
	cancelHref: string;
	oncancel?: () => void;
	onsubmit: () => void;
}

/**
 * One kind of intake channel, for the pages of its rules. `R` is its rule as the API serves it,
 * `F` the form of its editor, `L` the master data its pages load, `C` a condition of its tree,
 * `X` what its editor is given besides `ChannelFormProps`.
 */
export interface RuleChannel<
	R extends ChannelRule,
	F,
	L extends ChannelLookup,
	C extends TreeCondition,
	X extends object
> {
	/** The kind in the UI's addresses: `rules/<kind>/<id>`, `rules?kind=<kind>`. */
	kind: string;
	/** The parameter of a new rule's address that names its channel (`?mailbox=`). */
	query: string;
	/** The master data. */
	lookup: () => Promise<L>;
	/** A stored rule. */
	get: (id: string) => Promise<R>;
	/** A new rule, saved on or off. */
	create: (form: F, enabled: boolean) => Promise<R>;
	/** A stored rule changed, saved on or off. */
	change: (id: string, form: F, enabled: boolean) => Promise<R>;
	/** The form of a stored rule, or of a new one for the channel `wanted` names (else the
	 * first). */
	formOf: (rule: R | null, lookup: L, wanted: string | null) => F;
	validate: (form: F, spaces: readonly Space[]) => Record<string, string>;
	/** Where the places the API names lie in the form. */
	places: (form: F) => Places;
	/** The editor. */
	Form: Component<ChannelFormProps<F> & X>;
	/** What the editor is given besides `ChannelFormProps`. */
	formProps: (lookup: L) => X;
	/** The name of the channel the rule belongs to; none where it is not there. */
	placeOf: (rule: R, lookup: L) => string | undefined;
	treeOf: (rule: R) => TreeGroup<C>;
	conditionText: (condition: C) => string;
	/** What the rule does, in its words. */
	actionTexts: (rule: R, lookup: L) => string[];
	texts: {
		/** A rule without a name yet. */
		generic: () => string;
		newTitle: () => string;
		/** The address names no rule. */
		notFound: () => string;
		/** The label of the channel the rule belongs to. */
		place: () => string;
		/** A rule without conditions. */
		every: () => string;
	};
}
