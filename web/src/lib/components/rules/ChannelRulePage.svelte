<script
	lang="ts"
	generics="R extends ChannelRule, F, L extends ChannelLookup, C extends TreeCondition, D extends DryRunItem, X extends object"
>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-rules.md`.
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { ruleHref, rulesHref, savedRuleHref } from '#lib/addresses.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import type { DryRunItem } from '#lib/components/rules/ChannelDryRun.svelte';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import type { ChannelLookup, ChannelRule, RuleChannel } from '#lib/rule-channel.ts';
	import { saveErrorsAt } from '#lib/rules/errors.ts';
	import { RuleForm } from '#lib/rules/form.svelte.ts';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import { saveSwitchedOff } from '#lib/rules/save.ts';
	import type { TreeCondition } from '#lib/rules/tree.ts';
	import { stillHere } from '#lib/still-here.ts';

	// The editor of the rule of an intake channel (a mail rule's, a folder rule's), as the
	// document rules': a new one (`id` null; its channel from the address, `channel.query`) or a
	// stored one. It is saved switched off, in one request, and the dry run follows (as
	// `rules/save.ts` does). Checking and saving go the way of every rule (`RuleForm`): a refused
	// save stands next to the field, the condition, the group or the step the API names.
	let { channel, id }: { channel: RuleChannel<R, F, L, C, D, X>; id: string | null } = $props();

	let rule = $state<R | null>(null);
	let form = $state<F | null>(null);
	let initial = '';
	const loader = new RuleLoader<L>(
		() => channel.lookup(),
		() => channel.texts.notFound()
	);
	const lookup = $derived(loader.lookup);
	const saving = new RuleForm(stillHere());
	let leaving = $state(false);

	const changed = $derived(form !== null && JSON.stringify(form) !== initial);
	// To the rule, or to the list where there is none (a new one, one that is not there).
	const back = $derived(id && !loader.final ? ruleHref(id, channel.kind) : rulesHref(channel.kind));

	onMount(() =>
		loader.load(
			() => (id ? channel.get(id) : Promise.resolve(null)),
			(stored, loaded) => {
				rule = stored;
				form = channel.formOf(stored, loaded, page.url.searchParams.get(channel.query));
				initial = JSON.stringify(form);
			}
		)
	);

	async function save() {
		const held = form;
		if (!held || !saving.show(channel.validate(held, lookup?.spaces ?? []))) return;
		const saved = await saving.saveAt(
			() => saveSwitchedOff(channel, id, held),
			(error) => saveErrorsAt(error, channel.places(held))
		);
		if (!saved) return;
		leaving = true;
		await goto(savedRuleHref(saved.id, channel.kind));
	}

	const title = $derived(
		id
			? m.rule_edit_title({ name: rule?.name ?? channel.texts.generic() })
			: channel.texts.newTitle()
	);
</script>

<svelte:head><title>{title} · {m.nav_rules()} · {m.app_name()}</title></svelte:head>

<UnsavedGuard dirty={changed && !leaving} />

<div class="flex flex-col gap-6">
	<PageHeader
		{title}
		back={{ href: back, label: id ? (rule?.name ?? m.nav_rules()) : m.nav_rules() }}
	/>

	{#if loader.problem}
		<LoadProblem problem={loader.problem} onretry={loader.onretry} />
	{:else if !form || !lookup}
		<Loading />
	{:else}
		<channel.Form
			{...channel.formProps(lookup)}
			{form}
			users={lookup.users}
			spaces={lookup.spaces}
			stored={id !== null}
			errors={saving.errors}
			busy={saving.busy}
			error={saving.general}
			cancelHref={back}
			onsubmit={save}
		/>
	{/if}
</div>
