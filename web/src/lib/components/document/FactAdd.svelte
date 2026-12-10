<script lang="ts">
	import FactFields from '#lib/components/document/FactFields.svelte';
	import Select from '#lib/components/Select.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import type { FactDecision } from '#lib/facts.ts';
	import {
		IDENTIFIER_KINDS,
		NUMBER_KINDS,
		PERSON_KINDS,
		kindLabel,
		type IdentifierKind
	} from '#lib/identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';

	// A fact the sources did not find, added by a person: its kind (a person's kinds only for
	// admins) and the value as the document writes it.
	let {
		admin,
		busy = false,
		ondecide,
		oncancel
	}: {
		admin: boolean;
		busy?: boolean;
		ondecide: (decision: FactDecision) => void;
		oncancel: () => void;
	} = $props();

	const kinds = $derived([
		...new Set<IdentifierKind>([
			...NUMBER_KINDS,
			...IDENTIFIER_KINDS,
			...(admin ? PERSON_KINDS : [])
		])
	]);
	let kind = $state<IdentifierKind>('invoice_number');
	let value = $state('');
</script>

<Card.Root
	as="form"
	size="sm"
	class="flex flex-col gap-2.5"
	onsubmit={(event) => {
		event.preventDefault();
		if (value.trim()) ondecide({ action: 'add', kind, value: value.trim() });
	}}
>
	<span class="text-sm font-medium">{m.facts_add()}</span>
	<label class="flex flex-col gap-1 text-sm">
		<span class="text-xs text-muted-foreground">{m.facts_add_kind()}</span>
		<Select
			value={kind}
			onchange={(next) => (kind = next as IdentifierKind)}
			aria-label={m.facts_add_kind()}
			options={kinds.map((item) => ({ value: item, label: kindLabel(item) }))}
		/>
	</label>
	<FactFields bind:value />
	<div class="flex justify-end gap-2">
		<Button type="button" variant="ghost" size="sm" onclick={oncancel}>{m.cancel()}</Button>
		<Button type="submit" size="sm" {busy} disabled={!value.trim()}>{m.facts_add_save()}</Button>
	</div>
</Card.Root>
