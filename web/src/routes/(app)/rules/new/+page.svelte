<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { PAGES, savedRuleHref } from '#lib/addresses.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { resubmissionRuleModel, resubmissionRuleSpace } from '#lib/resubmission.ts';
	import RuleBuilder from '#lib/components/rules/RuleBuilder.svelte';
	import { describeError } from '#lib/errors.ts';
	import { loadRuleLookup, spaceOptions, type Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { RuleForm } from '#lib/rules/form.svelte.ts';
	import { newModel, toApi } from '#lib/rules/model.ts';
	import { rulePlaces } from '#lib/rules/places.ts';
	import { createSwitchedOff } from '#lib/rules/save.ts';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';

	// "Regel anlegen" at a resubmission (`?for=resubmission`, with the document's `space`) fills
	// in the rule that puts it up for review on its day; nothing is saved until one saves it.
	const wantedSpace = resubmissionRuleSpace(page.url.searchParams);
	const model = $state(wantedSpace !== null ? resubmissionRuleModel() : newModel());
	// Empty: the caller's personal space, once the spaces are known.
	let chosen = $state('');
	// What it was, to ask before changes are lost; no more once saved (`leaving`).
	const initial = JSON.stringify(toApi(model));
	let leaving = $state(false);
	// The space it was filled in for, which is no change of the person's.
	let filledPlace = '';
	const changed = $derived(
		(chosen !== '' && chosen !== filledPlace) || JSON.stringify(toApi(model)) !== initial
	);
	let lookup = $state<Lookup | null>(null);
	let problem = $state<string | null>(null);
	const form = new RuleForm(stillHere());

	// A rule belongs to a space the caller edits; admins also make global ones.
	const placesOf = (found: Lookup | null) =>
		rulePlaces(found?.spaces ?? [], found?.users ?? [], session.user?.id, session.isAdmin);
	const places = $derived(placesOf(lookup));
	const personal = $derived(
		lookup?.spaces.find((space) => space.personal_of === session.user?.id)?.id ?? ''
	);
	const place = $derived(chosen || personal);
	const targets = $derived(spaceOptions(lookup?.spaces ?? [], lookup?.users ?? [], session.user));

	function loadLookup() {
		problem = null;
		loadRuleLookup().then(
			(value) => {
				lookup = value;
				// The document's space, where the caller may make a rule there.
				if (wantedSpace && placesOf(value).some((entry) => entry.value === wantedSpace)) {
					chosen = filledPlace = wantedSpace;
				}
			},
			(error) => (problem = describeError(error))
		);
	}

	onMount(loadLookup);

	async function save() {
		if (!lookup || !form.check(model, lookup.fields)) return;
		const rule = await form.save(model, () => createSwitchedOff(place, toApi(model)), lookup);
		if (!rule) return;
		leaving = true;
		await goto(savedRuleHref(rule.id));
	}
</script>

<svelte:head><title>{m.rule_new_title()} · {m.app_name()}</title></svelte:head>

<UnsavedGuard dirty={changed && !leaving} />

<div class="flex flex-col gap-6">
	<PageHeader title={m.rule_new_title()} back={{ href: PAGES.rules, label: m.nav_rules() }} />

	{#if wantedSpace !== null}
		<Alert.Root variant="note" role="status">
			<Info />
			<Alert.Description>{m.rule_prefilled_resubmission()}</Alert.Description>
		</Alert.Root>
	{/if}

	{#if problem}
		<LoadProblem {problem} onretry={loadLookup} />
	{:else if !lookup}
		<Loading />
	{:else}
		<RuleBuilder
			{model}
			{place}
			{places}
			onplace={(next) => (chosen = next)}
			{lookup}
			{targets}
			errors={form.errors}
			dateFault={form.dateFault}
			missing={form.missing}
			general={form.general}
			busy={form.busy}
			cancelHref={PAGES.rules}
			onsubmit={save}
		/>
	{/if}
</div>
