<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import { ruleHref } from '#lib/addresses.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import RuleView from '#lib/components/rules/RuleView.svelte';
	import { formatMoment } from '#lib/i18n.ts';
	import { userName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import * as Card from '#lib/components/ui/card/index.ts';

	// One saved version of a rule, to read; it offers no restoring.
	const id = $derived(page.params.id ?? '');
	const number = $derived(Number(page.params.number ?? '0'));
	let version = $state<components['schemas']['RuleVersionOut'] | null>(null);
	const loader = new RuleLoader(undefined, m.rule_version_not_found);
	// An address without a number names no version: no "Version NaN" as the title.
	const heading = $derived(
		Number.isInteger(number) ? m.rule_version_n({ number }) : m.thing_rule_version()
	);
	const title = $derived(
		version ? m.rule_version_title({ name: version.name, number: version.version }) : heading
	);
	const lookup = $derived(loader.lookup);
	const problem = $derived(loader.problem);

	$effect(() => {
		const [wantedId, wantedNumber] = [id, number];
		version = null;
		untrack(() =>
			loader.load(
				() =>
					unwrap(
						api.GET('/api/v1/rules/{id}/versions/{number}', {
							params: { path: { id: wantedId, number: wantedNumber } }
						})
					),
				(found) => (version = found)
			)
		);
	});

	const author = $derived(userName(lookup?.users ?? [], version?.created_by));
</script>

<svelte:head>
	<title>{title} · {m.app_name()}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader {title} back={{ href: ruleHref(id), label: version?.name ?? m.nav_rules() }}>
		{#snippet below()}
			{#if version}
				<span class="text-sm text-muted-foreground">
					{m.rule_version_meta({
						date: formatMoment(version.created_at),
						user: author
					})} · {m.rule_priority_short({ priority: version.priority })}
				</span>
			{/if}
		{/snippet}
	</PageHeader>
	<PanelState {problem} loading={!version} onretry={loader.onretry} />
	{#if version}
		<p class="text-sm text-muted-foreground">{m.rule_version_hint()}</p>
		<Card.Root as="section">
			<RuleView definition={version} {lookup} />
		</Card.Root>
	{/if}
</div>
