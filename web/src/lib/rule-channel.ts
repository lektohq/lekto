/**
 * What a kind of intake channel gives the pages of its rules, a mail rule's
 * (`#lib/mail-rule-channel.ts`) and a folder rule's (`#lib/folder-rule-channel.ts`): where the
 * rules stand in the UI and in the API, the master data they load, their form and its check,
 * how a rule reads, a row of its dry run, and the words of the kind. The pages themselves stand
 * once (`ChannelRulePage`, `ChannelRuleView`, `ChannelRuleDetail`, `ChannelRuleApply`).
 */
import type { Component } from 'svelte';
import type { RuleChannelKind } from '#lib/addresses.ts';
import type { DryRunItem, DryRunTexts } from '#lib/components/rules/ChannelDryRun.svelte';
import type { IntakeSpace, UserName } from '#lib/masterdata.svelte.ts';
import type { Reason } from '#lib/reasons.ts';
import type { Places } from '#lib/rules/errors.ts';
import type { TreeCondition, TreeGroup } from '#lib/rules/tree.ts';

/** What every rule of a channel has. */
export interface ChannelRule {
	id: string;
	name: string;
	enabled: boolean;
	priority: number;
	/** Why Lekto paused it. */
	disabled_reason: Reason | null;
}

/** What the pages of every channel's rules load besides the rule. */
export interface ChannelLookup {
	users: UserName[];
	spaces: IntakeSpace[];
}

/** What the editor of every channel's rules is given; the channel adds its own (`formProps`). */
export interface ChannelFormProps<F> {
	form: F;
	users: UserName[];
	spaces: IntakeSpace[];
	/** A stored rule: it keeps its channel. */
	stored: boolean;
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
 * `D` an item of its dry run, `X` what its editor is given besides `ChannelFormProps`.
 */
export interface RuleChannel<
	R extends ChannelRule,
	F,
	L extends ChannelLookup,
	C extends TreeCondition,
	D extends DryRunItem,
	X extends object
> {
	/** The kind in the UI's addresses: `rules/<kind>/<id>`, `rules?kind=<kind>`. */
	kind: RuleChannelKind;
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
	/** A stored rule deleted. */
	remove: (id: string) => Promise<unknown>;
	/** A rule switched on or off; `said` in place of the usual toast (`lib/rules/switch.ts`). */
	switch: (id: string, enabled: boolean, said?: string) => Promise<R | null>;
	/** What the rule as it is stored would do with the channel's latest items. */
	dryRun: (rule: R) => Promise<D[]>;
	/** The form of a stored rule, or of a new one for the channel `wanted` names (else the
	 * first). */
	formOf: (rule: R | null, lookup: L, wanted: string | null) => F;
	validate: (form: F, spaces: readonly IntakeSpace[]) => Record<string, string>;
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
	/** A row of the dry run: what it opens with, and what follows in a line. */
	row: (item: D) => { title: string; details: string[] };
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
		/** The badge of the channel the rule belongs to, in the head of its page. */
		badge: (name: string) => string;
		deleteConfirm: () => string;
		/** The hint of the dry run, after a save and otherwise. */
		savedHint: () => string;
		applyHint: () => string;
		/** The channel has no items yet. */
		dryRunNone: () => string;
		/** The words of the dry run, in the language of the moment. */
		dryRun: () => DryRunTexts;
		/** The toast of a rule switched on that takes `count` waiting items; none for none. */
		switchedOn: (count: number) => string | undefined;
	};
}
