<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { PAGES, webhookHref } from '#lib/addresses.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ChannelLoader } from '#lib/channel-page.svelte.ts';
	import WebhookForm from '#lib/components/WebhookForm.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import PresetExportButton from '#lib/components/presets/PresetExportButton.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';

	const id = $derived(page.params.id ?? '');
	const loader = new ChannelLoader({
		id: () => id,
		load: (wanted) =>
			unwrap(api.GET('/api/v1/webhooks/{id}', { params: { path: { id: wanted } } })),
		notFound: m.webhook_not_found
	});
	const webhook = $derived(loader.channel);
	const failure = $derived(loader.failure);

	$effect(() => {
		loader.forget();
		void loader.load(id);
	});
</script>

<svelte:head>
	<title
		>{webhook ? m.webhook_edit_named({ name: webhook.name }) : m.webhook_edit_generic()} · {m.app_name()}</title
	>
</svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader
		title={webhook ? m.webhook_edit_named({ name: webhook.name }) : m.webhook_edit_generic()}
		back={{
			href: failure?.final ? PAGES.webhooks : webhookHref(id),
			label: webhook?.name ?? m.nav_webhooks()
		}}
	>
		{#snippet actions()}
			{#if webhook}
				<PresetExportButton thing={{ kind: 'webhook', id: webhook.id, name: webhook.name }} />
			{/if}
		{/snippet}
	</PageHeader>

	{#if failure}
		<LoadProblem
			problem={failure.text}
			onretry={failure.final ? undefined : () => loader.load(id)}
		/>
	{/if}
	{#if !webhook}
		{#if !failure}<Loading />{/if}
	{:else}
		{#key webhook.id}
			<WebhookForm
				{webhook}
				cancelHref={webhookHref(webhook.id)}
				ondone={(saved) => goto(webhookHref(saved))}
			/>
		{/key}
	{/if}
</div>
