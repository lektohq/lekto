<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Check from '@lucide/svelte/icons/check';
	import { PROFILE_LIMITS } from '#lib/profile.ts';
	import Plus from '@lucide/svelte/icons/plus';
	import { onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import Select from '#lib/components/Select.svelte';
	import UserManage from '#lib/components/UserManage.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatDate } from '#lib/i18n.ts';
	import { userLabel } from '#lib/masterdata.svelte.ts';
	import { home } from '#lib/navigation.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';

	type User = components['schemas']['UserOut'];
	type Role = components['schemas']['Role'];

	let users = $state<User[] | null>(null);
	let problem = $state<string | null>(null);
	let managing = $state<string | null>(null);
	let creating = $state(false);
	let username = $state('');
	let displayName = $state('');
	let role = $state<Role>('user');
	let password = $state('');

	async function load() {
		try {
			users = await unwrap(api.GET('/api/v1/users'));
			problem = null;
		} catch (failure) {
			problem = describeError(failure);
		}
	}
	onMount(() => {
		if (session.isAdmin) void load();
	});

	function openCreate() {
		username = '';
		displayName = '';
		role = 'user';
		password = '';
		creating = true;
	}

	// Run by the dialog's form (`FormDialog`): busy meanwhile, the error shown when it throws.
	async function create() {
		await unwrap(
			api.POST('/api/v1/users', {
				body: {
					username: username.trim(),
					role,
					...(displayName.trim() ? { display_name: displayName.trim() } : {}),
					...(password ? { password } : {})
				}
			})
		);
		toast.success(m.user_created());
		await load();
	}
</script>

<svelte:head><title>{m.nav_users()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_users()}>
		{#snippet actions()}
			{#if session.isAdmin}
				<Button onclick={openCreate}>
					<Plus aria-hidden="true" />
					{m.user_new()}
				</Button>
			{/if}
		{/snippet}
	</PageHeader>

	{#if !session.isAdmin}
		<!-- No retry; the way back is the overview. -->
		<LoadProblem problem={m.admin_only()}>
			<Button variant="outline" href={home()}>{m.error_home()}</Button>
		</LoadProblem>
	{:else if problem}
		<LoadProblem {problem} onretry={load} />
	{:else if !users}
		<Loading />
	{:else}
		<ul class="flex flex-col gap-2">
			{#each users as user (user.id)}
				<!-- The name opens the account's editor and takes the whole row; the pencil stands
				above it (web/DESIGN.md, "Lists"). -->
				<Card.Root as="li" size="row" class="relative flex flex-wrap items-center gap-3">
					<div class="flex min-w-0 flex-1 flex-col gap-1">
						<span class="flex flex-wrap items-center gap-2">
							<button
								type="button"
								class="truncate text-left font-medium after:absolute after:inset-0 hover:underline"
								onclick={() => (managing = user.id)}
							>
								{userLabel(user)}
							</button>
							<Badge variant={user.active ? 'green' : 'muted'}>
								{#if user.active}<Check aria-hidden="true" />{/if}
								{user.active ? m.user_active() : m.user_inactive()}
							</Badge>
						</span>
						<span class="truncate text-sm text-muted-foreground">
							{[
								userLabel(user) === user.username ? null : user.username,
								user.role === 'admin' ? m.role_admin() : m.role_user(),
								user.created_at ? m.user_created_on({ date: formatDate(user.created_at) }) : null
							]
								.filter(Boolean)
								.join(' · ')}
						</span>
					</div>
					<EditButton
						class="relative z-10"
						label={m.user_manage_named({ name: userLabel(user) })}
						onclick={() => (managing = user.id)}
					/>
				</Card.Root>
			{/each}
		</ul>
	{/if}
</div>

<FormDialog
	bind:open={creating}
	title={m.user_new()}
	submitLabel={m.create()}
	disabled={username.trim() === ''}
	action={create}
>
	<Field.Field>
		<Field.Label for="new-username">{m.login_username()}</Field.Label>
		<Input
			id="new-username"
			bind:value={username}
			maxlength={PROFILE_LIMITS.username}
			autocomplete="off"
			required
		/>
	</Field.Field>
	<Field.Field>
		<Field.Label for="new-display-name">{m.profile_display_name()}</Field.Label>
		<Input
			id="new-display-name"
			bind:value={displayName}
			maxlength={PROFILE_LIMITS.displayName}
			autocomplete="off"
		/>
		<Field.Description>{m.profile_display_name_hint()}</Field.Description>
	</Field.Field>
	<Field.Field>
		<Field.Label for="new-role">{m.user_role()}</Field.Label>
		<Select
			id="new-role"
			value={role}
			options={[
				{ value: 'user', label: m.role_user() },
				{ value: 'admin', label: m.role_admin() }
			]}
			onchange={(value) => (role = value as Role)}
		/>
	</Field.Field>
	<Field.Field>
		<Field.Label for="new-password">{m.user_start_password()}</Field.Label>
		<Input id="new-password" type="password" autocomplete="new-password" bind:value={password} />
		<Field.Description>{m.password_rules()}</Field.Description>
	</Field.Field>
</FormDialog>

{#if managing}
	<UserManage
		bind:open={() => managing !== null, (open) => !open && (managing = null)}
		userId={managing}
		onchanged={load}
	/>
{/if}
