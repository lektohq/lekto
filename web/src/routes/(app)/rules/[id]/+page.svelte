<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Check from '@lucide/svelte/icons/check';
	import { PAGES, ruleApplyHref, ruleEditHref, ruleVersionHref } from '#lib/addresses.ts';
	import { switchRule } from '#lib/rules/switch.ts';
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import RuleHeader from '#lib/components/rules/RuleHeader.svelte';
	import RuleView from '#lib/components/rules/RuleView.svelte';
	import TitlePatternBadge from '#lib/components/rules/TitlePatternBadge.svelte';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { formatMoment } from '#lib/i18n.ts';
	import { userName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import { canApplyRule, canChangeRule } from '#lib/permissions.ts';
	import { conditionsDropped } from '#lib/rules/model.ts';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import { moves, placeLabel, placeOf } from '#lib/rules/places.ts';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { onChange } from '#lib/watch.svelte.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import PanelState from '#lib/components/PanelState.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';

	type Rule = components['schemas']['RuleOut'];
	type Version = components['schemas']['RuleVersionOut'];

	const id = $derived(page.params.id ?? '');
	const loader = new RuleLoader();
	let loaded = $state<Rule | null>(null);
	// Gone, or no longer the caller's: nothing of it stays.
	const rule = $derived(loader.final ? null : loaded);
	let versions = $state<Version[]>([]);
	const lookup = $derived(loader.lookup);
	const problem = $derived(loader.problem);
	let removing = $state(false);
	let busy = $state(false);

	const spaces = $derived(lookup?.spaces ?? []);
	const users = $derived(lookup?.users ?? []);
	const placeName = $derived(
		rule ? placeLabel(placeOf(rule), spaces, users, session.user?.id, m.rule_global) : ''
	);
	const moved = $derived(moves(versions));
	const placed = (place: string) => placeLabel(place, spaces, users, session.user?.id);

	/** The rule and its versions; `fresh` loads the names they show anew as well. */
	function load(fresh = false) {
		const wanted = id;
		return loader.load(
			() =>
				Promise.all([
					unwrap(api.GET('/api/v1/rules/{id}', { params: { path: { id: wanted } } })),
					unwrap(api.GET('/api/v1/rules/{id}/versions', { params: { path: { id: wanted } } }))
				]),
			([found, history]) => {
				loaded = found;
				versions = [...history].reverse();
			},
			{ fresh }
		);
	}

	// Another rule in the URL: the one before goes at once, with the question about deleting it;
	// a late answer for it is dropped.
	const here = stillHere(() => id);
	$effect(() => {
		void id;
		untrack(() => {
			loaded = null;
			busy = removing = false;
			void load();
		});
	});

	// Again after a master data dialog saved, with the names the rule shows.
	onChange(
		() => masterDataDialogs.changed,
		() => void load(true)
	);

	async function switchOne(enabled: boolean) {
		if (!rule) return;
		const still = here();
		busy = true;
		const changed = await switchRule(rule.id, enabled);
		if (!still()) return;
		loaded = changed ?? loaded;
		busy = false;
	}

	async function remove() {
		const still = here();
		await unwrap(api.DELETE('/api/v1/rules/{id}', { params: { path: { id } } }));
		toast.success(m.rule_deleted());
		if (still()) await goto(PAGES.rules);
	}
</script>

<svelte:head><title>{rule?.name ?? m.rule_generic()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<RuleHeader
		title={rule?.name ?? m.rule_generic()}
		back={{ href: PAGES.rules, label: m.nav_rules() }}
		{rule}
		canChange={rule !== null && canChangeRule(rule, session.user, spaces)}
		canApply={rule !== null && canApplyRule(rule, session.user, spaces)}
		{busy}
		editHref={ruleEditHref(id)}
		applyHref={ruleApplyHref(id)}
		disabledReason={rule?.disabled_reason ? reasonText(rule.disabled_reason) : null}
		onswitch={switchOne}
		ondelete={() => (removing = true)}
	>
		{#snippet badges()}
			{#if rule}
				<Badge variant="note">{placeName}</Badge>
				{#if rule.managed_by_document_type_id}
					<TitlePatternBadge
						documentTypeId={rule.managed_by_document_type_id}
						name={rule.name}
						ruleId={rule.id}
					/>
				{/if}
				{#if !canChangeRule(rule, session.user, spaces)}
					<!-- The switch says it where the reader may change it. -->
					<Badge variant={rule.enabled ? 'green' : 'muted'}>
						{#if rule.enabled}<Check aria-hidden="true" />{/if}
						{rule.enabled ? m.rule_on() : m.rule_off()}
					</Badge>
				{/if}
			{/if}
		{/snippet}
		{#snippet extra()}
			{#if rule?.managed_by_document_type_id}
				<p class="max-w-prose text-sm text-muted-foreground">
					{m.rule_title_pattern_hint({ type: rule.name })}
				</p>
			{/if}
		{/snippet}
	</RuleHeader>

	<PanelState {problem} loading={!rule} onretry={loader.onretry} />
	{#if rule}
		<Card.Root as="section">
			<RuleView definition={rule} {lookup} />
		</Card.Root>

		<section class="flex flex-col gap-3" aria-labelledby="rule-versions">
			<SectionTitle id="rule-versions">{m.rule_versions()}</SectionTitle>
			<!-- A version's link is a line of text: its hit area is 24 px tall with a mouse and 44 px
			     on a phone, where the rows stand that far apart. -->
			<ul class="flex flex-col gap-1 max-sm:gap-6">
				{#each versions as version (version.version)}
					<li class="flex flex-wrap items-center gap-2 text-sm">
						<a
							href={ruleVersionHref(rule.id, version.version)}
							class="relative font-medium after:absolute after:inset-x-0 after:-inset-y-0.5 hover:underline max-sm:hit-area"
						>
							{m.rule_version_n({ number: version.version })}
						</a>
						{#if version.version === rule.version}
							<Badge variant="primary">{m.rule_version_current()}</Badge>
						{/if}
						<span class="text-muted-foreground">
							{m.rule_version_meta({
								date: formatMoment(version.created_at),
								user: userName(users, version.created_by)
							})}
						</span>
						{#if moved.get(version.version)}
							{const [from, to] = $derived(moved.get(version.version) ?? ['', ''])}
							<span class="text-muted-foreground">
								· {m.rule_version_moved({ from: placed(from), to: placed(to) })}
							</span>
						{/if}
						{#if conditionsDropped(version)}
							<span class="text-muted-foreground">· {m.rule_conditions_dropped()}</span>
						{/if}
					</li>
				{/each}
			</ul>
		</section>
	{/if}
</div>

<ConfirmDialog
	bind:open={removing}
	title={m.rule_delete({ name: rule?.name ?? '' })}
	description={m.rule_delete_confirm()}
	confirmLabel={m.delete_title()}
	onconfirm={remove}
/>
