<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import Plus from '@lucide/svelte/icons/plus';
	import Select from '#lib/components/Select.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { factFilter, factFilterLabel } from '#lib/facts.ts';
	import {
		IDENTIFIER_KINDS,
		NUMBER_KINDS,
		PERSON_KINDS,
		kindLabel,
		type IdentifierKind
	} from '#lib/identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';
	import Chip from '#lib/components/Chip.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { refOf } from '#lib/fact-refs.svelte.ts';

	// The facts the documents have: those chosen, each to let go, and one more by its kind and
	// value, the value open for any. A person's kinds only for admins. A typed value enters the
	// filter as its
	// reference, never as written (web/DESIGN.md, "No plain data in addresses"); one that is
	// none of its kind says why below the field.
	let {
		facts,
		admin,
		onchange
	}: {
		facts: readonly string[];
		admin: boolean;
		onchange: (facts: string[]) => void;
	} = $props();

	const kinds = $derived([
		...new Set<IdentifierKind>([
			...NUMBER_KINDS,
			...IDENTIFIER_KINDS,
			...(admin ? PERSON_KINDS : [])
		])
	]);
	let kind = $state<string>(NUMBER_KINDS[0]);
	let value = $state('');
	let busy = $state(false);
	let problem = $state<string | null>(null);
	const errorId = $props.id();
	const ready = $derived(Boolean(kind) && !busy);

	async function add() {
		if (!ready) return;
		const written = value.trim();
		let ref: string | null = null;
		if (written) {
			busy = true;
			try {
				ref = await refOf(kind as IdentifierKind, written);
			} catch (error) {
				problem = describeError(error);
				return;
			} finally {
				busy = false;
			}
		}
		const fact = factFilter(kind as IdentifierKind, ref);
		if (!facts.includes(fact)) onchange([...facts, fact]);
		value = '';
	}
</script>

<div class="flex flex-col gap-2">
	{#each facts as fact (fact)}
		<Chip
			variant="selected"
			class="self-start"
			removeLabel={m.filter_remove({ name: factFilterLabel(fact) })}
			onremove={() => onchange(facts.filter((entry) => entry !== fact))}
		>
			{factFilterLabel(fact)}
		</Chip>
	{/each}
	<form
		class="flex flex-col gap-2"
		novalidate
		onsubmit={(event) => {
			event.preventDefault();
			void add();
		}}
	>
		<Select
			aria-label={m.facts_add_kind()}
			value={kind}
			onchange={(next) => {
				kind = next;
				problem = null;
			}}
			options={kinds.map((item) => ({ value: item, label: kindLabel(item) }))}
			class="h-9 w-full"
		/>
		<Input
			class="h-9 font-mono"
			bind:value
			oninput={() => (problem = null)}
			aria-label={m.facts_decide_value()}
			aria-invalid={problem ? true : undefined}
			aria-describedby={problem ? errorId : undefined}
			placeholder={m.filter_fact_value()}
			autocomplete="off"
			spellcheck="false"
		/>
		{#if problem}<Field.Error id={errorId}>{problem}</Field.Error>{/if}
		<Button type="submit" variant="outline" size="sm" class="self-start" disabled={!ready}>
			<Plus aria-hidden="true" />
			{m.filter_fact_add()}
		</Button>
	</form>
</div>
