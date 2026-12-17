<script lang="ts">
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { KIND_NAMES, optionsOf, type PresetKind, type PresetLookup } from '#lib/presets.ts';
	import { session } from '#lib/session.svelte.ts';

	// The one here that a thing of a preset stands for: one of the same kind, never another
	// (a contact for a contact, a type group for a type group).
	let {
		kind,
		lookup,
		value,
		label,
		onchange
	}: {
		kind: PresetKind;
		lookup: PresetLookup;
		/** The id chosen; empty for none yet. */
		value: string;
		/** Names the field: the thing it is for ("Kontakt „Finanzamt“ zuordnen"). */
		label: string;
		onchange: (id: string) => void;
	} = $props();

	const options = $derived(optionsOf(kind, lookup, session.user?.id));
</script>

<SearchSelect
	{value}
	{options}
	aria-label={label}
	title={m.preset_pick({ kind: KIND_NAMES[kind]() })}
	placeholder={m.preset_pick({ kind: KIND_NAMES[kind]() })}
	{onchange}
/>
