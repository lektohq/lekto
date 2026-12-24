<script lang="ts">
	import { NEW_WEBHOOK, webhookEditHref, webhookHref } from '#lib/addresses.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { switchedOffFailing } from '#lib/webhooks.ts';
	import Plus from '@lucide/svelte/icons/plus';
	import { onMount } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import ListRow from '#lib/components/ListRow.svelte';
	import WebhookMarks from '#lib/components/WebhookMarks.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import { switchWebhook } from '#lib/rules/switch.ts';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import { withChanged } from '#lib/entries.ts';
	import { describeError } from '#lib/errors.ts';
	import { userName, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import PresetNewMenu from '#lib/components/presets/PresetNewMenu.svelte';
	import Loading from '#lib/components/Loading.svelte';

	type Webhook = components['schemas']['WebhookOut'];

	let hooks = $state<Webhook[] | null>(null);
	let users = $state<UserName[]>([]);
	let problem = $state<string | null>(null);
	const ownerName = (id: string) => userName(users, id);
	// The webhook being switched, its switch disabled meanwhile.
	let busy = $state<string | null>(null);

	async function switchOne(hook: Webhook, active: boolean) {
		busy = hook.id;
		const changed = await switchWebhook(hook.id, active);
		if (changed && hooks) hooks = withChanged(hooks, changed);
		busy = null;
	}

	async function load() {
		try {
			[hooks, users] = await Promise.all([
				unwrap(api.GET('/api/v1/webhooks')),
				// Only an admin sees whose a webhook is.
				session.isAdmin ? unwrap(api.GET('/api/v1/users')) : []
			]);
			problem = null;
		} catch (error) {
			problem = describeError(error);
		}
	}
	onMount(() => void load());
</script>

<svelte:head><title>{m.nav_webhooks()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_webhooks()}>
		{#snippet actions()}
			<PresetNewMenu
				label={m.webhook_new()}
				href={NEW_WEBHOOK}
				kind="webhook"
				title={m.preset_import_webhooks()}
				onimported={() => void load()}
			/>
		{/snippet}
	</PageHeader>

	{#if problem}
		<LoadProblem {problem} onretry={load} />
	{:else if !hooks}
		<Loading />
	{:else if hooks.length === 0}
		<EmptyNote>
			{m.webhook_none()}
			{#snippet action()}
				<a href={NEW_WEBHOOK} class={cn(buttonVariants({ variant: 'outline' }))}>
					<Plus aria-hidden="true" />
					{m.webhook_new()}
				</a>
			{/snippet}
		</EmptyNote>
	{:else}
		<ul class="flex flex-col gap-2">
			{#each hooks as hook (hook.id)}
				<ListRow name={hook.name} href={webhookHref(hook.id)}>
					{#snippet badges()}
						<WebhookMarks webhook={hook} />
						{#if session.isAdmin && hook.owner_id !== session.user?.id}
							<Badge variant="outline">{ownerName(hook.owner_id)}</Badge>
						{/if}
					{/snippet}
					{#snippet lines()}
						<span class="truncate font-mono text-sm text-muted-foreground">{hook.url}</span>
						{#if switchedOffFailing(hook)}
							<span class="text-sm text-destructive">
								{m.webhook_failing({ count: formatNumber(hook.failed_streak) })}
							</span>
						{/if}
					{/snippet}
					{#snippet controls()}
						<Switch
							bind:checked={() => hook.active, (active) => switchOne(hook, active)}
							disabled={busy === hook.id}
							aria-label={hook.active
								? m.webhook_switch_off({ name: hook.name })
								: m.webhook_switch_on({ name: hook.name })}
						/>
						<EditButton
							label={m.webhook_edit_named({ name: hook.name })}
							href={webhookEditHref(hook.id)}
						/>
					{/snippet}
				</ListRow>
			{/each}
		</ul>
	{/if}
</div>
