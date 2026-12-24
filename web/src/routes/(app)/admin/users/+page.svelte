<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Check from '@lucide/svelte/icons/check';
	import Lock from '@lucide/svelte/icons/lock';
	import ShieldCheck from '@lucide/svelte/icons/shield-check';
	import { page } from '$app/state';
	import { tabFrom, tabLink } from '#lib/addresses.ts';
	import { PROFILE_LIMITS } from '#lib/profile.ts';
	import Plus from '@lucide/svelte/icons/plus';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import { onMount, tick } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import FoldedGroup from '#lib/components/FoldedGroup.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import RoleDialog from '#lib/components/RoleDialog.svelte';
	import TabBar from '#lib/components/TabBar.svelte';
	import Select from '#lib/components/Select.svelte';
	import UserManage from '#lib/components/UserManage.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { withChanged, without } from '#lib/entries.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { loader } from '#lib/loader.svelte.ts';
	import { userLabel } from '#lib/masterdata.svelte.ts';
	import { home } from '#lib/navigation.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { roleNames, roleSummary, type Role as CustomRole } from '#lib/roles.ts';
	import { session } from '#lib/session.svelte.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';

	type User = components['schemas']['UserOut'];
	type Role = components['schemas']['Role'];

	let users = $state<User[] | null>(null);
	let roles = $state<CustomRole[]>([]);
	// The users, or the roles (`?tab=roles`).
	const tab = $derived(tabFrom(page.url.searchParams, ['users', 'roles'], 'users'));
	// The role in its dialog: one to change, or `null` for a new one; closed, `undefined`.
	let editing = $state<CustomRole | null | undefined>(undefined);
	let managing = $state<string | null>(null);
	let restoring = $state<User | null>(null);
	// The names of the kept users, and the one the focus goes to as the restore dialog closes: the
	// restored user's, their row among the deleted being gone.
	const names: Record<string, HTMLElement | null> = $state({});
	let restoredName = $state<HTMLElement | null>(null);
	let deletedOpen = $state(false);
	// The deleted users stand apart, folded away, the last deleted first; they have no editor.
	const kept = $derived((users ?? []).filter((user) => !user.deleted_at));
	const deleted = $derived(
		(users ?? [])
			.filter((user) => user.deleted_at)
			.toSorted((a, b) => (b.deleted_at ?? '').localeCompare(a.deleted_at ?? ''))
	);
	// A deleted user's name without "(gelöscht)": the badge says it here.
	const plainName = (user: User) => user.display_name ?? user.username;
	const admins = $derived(kept.filter((user) => user.role === 'admin').length);
	const membersCount = (count: number) =>
		count === 1 ? m.role_members_count_one() : m.role_members_count({ count: formatNumber(count) });
	// What a user is: an admin, or a user with the names of their roles.
	const roleLine = (user: User) => {
		if (user.role === 'admin') return m.role_admin();
		const names = roleNames(roles, user.roles ?? []);
		return names.length > 0 ? names.join(', ') : m.role_user();
	};
	let creating = $state(false);
	/** "Neue Rolle" or "Neuer Nutzer", as the tab has it. */
	let newButton = $state<HTMLElement | null>(null);
	let username = $state('');
	let displayName = $state('');
	let role = $state<Role>('user');
	let password = $state('');

	const list = loader(
		() => Promise.all([unwrap(api.GET('/api/v1/users')), unwrap(api.GET('/api/v1/roles'))]),
		(found) => ([users, roles] = found)
	);
	onMount(() => {
		if (session.isAdmin) void list.load();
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
		void list.load();
	}

	// A dialog closes once the API has confirmed; the lists load behind it. What changed or went
	// stands in them at once (web/DESIGN.md, "Saving and leaving").
	function userDeleted(id: string) {
		if (users) users = without(users, id);
		focusAfterDelete(newButton);
		void list.load();
	}

	function roleSaved(saved: CustomRole, created: boolean) {
		toast.success(created ? m.role_created() : m.role_saved());
		roles = withChanged(roles, saved);
		void list.load();
	}

	function roleDeleted(id: string) {
		toast.success(m.role_deleted());
		roles = without(roles, id);
		focusAfterDelete(newButton);
		void list.load();
	}

	function askRestore(user: User) {
		restoredName = null;
		restoring = user;
	}

	// The list read anew, and the focus to go to the user's name once the dialog closes.
	async function reload(id: string) {
		await list.load();
		await tick();
		restoredName = names[id] ?? null;
	}

	// Run by the restore dialog (`ConfirmDialog`): it closes when it succeeds. A conflict (the
	// user is no longer deleted) closes it too and reads the list anew; its message still shows.
	async function restore() {
		if (!restoring) return;
		const { id } = restoring;
		try {
			await unwrap(api.POST('/api/v1/users/{id}/restore', { params: { path: { id } } }));
		} catch (failure) {
			if (failure instanceof ApiError && failure.status === 409) {
				await reload(id);
				restoring = null;
			}
			throw failure;
		}
		toast.success(m.user_restored());
		await reload(id);
	}
</script>

<svelte:head><title>{m.nav_users()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_users()}>
		{#snippet actions()}
			{#if session.isAdmin && tab === 'roles'}
				<Button bind:ref={newButton} onclick={() => (editing = null)}>
					<Plus aria-hidden="true" />
					{m.role_new()}
				</Button>
			{:else if session.isAdmin}
				<Button bind:ref={newButton} onclick={openCreate}>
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
	{:else if list.problem}
		<LoadProblem problem={list.problem} onretry={list.load} />
	{:else if !users}
		<Loading />
	{:else}
		<TabBar
			label={m.nav_users()}
			tabs={[
				{ key: 'users', href: tabLink('users'), label: m.nav_users(), count: kept.length },
				{ key: 'roles', href: tabLink('roles'), label: m.user_roles(), count: roles.length + 1 }
			]}
			current={tab}
		/>
		{#if tab === 'roles'}
			<div class="flex flex-col gap-3">
				<ul class="flex flex-col gap-2">
					<!-- Admin, built in: nobody changes it; who has it, each user's dialog says. -->
					<Card.Root as="li" size="row" class="flex items-center gap-3">
						<ShieldCheck class="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
						<div class="flex min-w-0 flex-1 flex-col gap-1">
							<span class="flex flex-wrap items-center gap-2">
								<span class="truncate font-medium">{m.role_admin()}</span>
								<Badge variant="muted"><Lock aria-hidden="true" />{m.role_builtin()}</Badge>
							</span>
							<span class="text-sm break-words text-muted-foreground">
								{m.role_admin_line()} · {membersCount(admins)}
							</span>
						</div>
					</Card.Root>
					{#each roles as role (role.id)}
						<Card.Root as="li" size="row" class="relative flex flex-wrap items-center gap-3">
							<div class="flex min-w-0 flex-1 flex-col gap-1">
								<button
									type="button"
									class="truncate text-left font-medium after:absolute after:inset-0 hover:underline"
									onclick={() => (editing = role)}
								>
									{role.name}
								</button>
								<span class="text-sm break-words text-muted-foreground">
									{roleSummary(role.rights)} · {membersCount(role.members.length)}
								</span>
							</div>
							<EditButton
								class="relative z-10"
								label={m.role_edit_named({ name: role.name })}
								onclick={() => (editing = role)}
							/>
						</Card.Root>
					{/each}
				</ul>
				<p class="text-sm text-muted-foreground">{m.roles_without()}</p>
			</div>
		{:else}
			<ul class="flex flex-col gap-2">
				{#each kept as user (user.id)}
					<!-- The name opens the account's editor and takes the whole row; the pencil stands
				above it (web/DESIGN.md, "Lists"). -->
					<Card.Root as="li" size="row" class="relative flex flex-wrap items-center gap-3">
						<div class="flex min-w-0 flex-1 flex-col gap-1">
							<span class="flex flex-wrap items-center gap-2">
								<button
									bind:this={names[user.id]}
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
							<!-- Wraps rather than cuts: on a phone the role and the date stay. -->
							<span class="text-sm break-words text-muted-foreground">
								{[
									userLabel(user) === user.username ? null : user.username,
									roleLine(user),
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
			{#if deleted.length > 0}
				<!-- Below a column of cards, not at the end of one: without the line above
			(web/DESIGN.md, "The deleted users"). -->
				<FoldedGroup
					bind:open={deletedOpen}
					class="border-t-0"
					count={m.users_deleted_count({ count: formatNumber(deleted.length) })}
					hint={m.users_deleted_hint()}
				>
					<ul class="flex flex-col gap-2 pt-2">
						{#each deleted as user (user.id)}
							<!-- No editor: restoring is all there is to do. -->
							<Card.Root as="li" size="row" class="flex flex-wrap items-center gap-3 bg-surface">
								<div class="flex min-w-0 flex-1 flex-col gap-1">
									<span class="flex flex-wrap items-center gap-2">
										<span class="truncate font-medium">{plainName(user)}</span>
										<Badge variant="muted">
											{m.user_deleted_badge()}
										</Badge>
									</span>
									<!-- Wraps rather than cuts: on a phone the role and the date stay. -->
									<span class="text-sm break-words text-muted-foreground">
										{[
											plainName(user) === user.username ? null : user.username,
											roleLine(user),
											user.deleted_at
												? m.user_deleted_on({ date: formatDate(user.deleted_at) })
												: null
										]
											.filter(Boolean)
											.join(' · ')}
									</span>
								</div>
								<!-- On a phone only the icon, its name for a screen reader (as in the trash). -->
								<Button
									variant="outline"
									size="sm-phone-icon"
									class="shrink-0"
									aria-label={m.user_restore_named({ name: plainName(user) })}
									onclick={() => askRestore(user)}
								>
									<RotateCcw aria-hidden="true" />
									<span class="max-sm:sr-only">{m.user_restore()}</span>
								</Button>
							</Card.Root>
						{/each}
					</ul>
				</FoldedGroup>
			{/if}
		{/if}
	{/if}
</div>

<ConfirmDialog
	bind:open={() => restoring !== null, (open) => !open && (restoring = null)}
	title={m.user_restore_named({ name: restoring ? plainName(restoring) : '' })}
	description={m.user_restore_confirm({ name: restoring ? plainName(restoring) : '' })}
	detail={m.user_restore_next()}
	confirmLabel={m.user_restore()}
	destructive={false}
	returnTo={restoredName}
	onconfirm={restore}
/>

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
		{roles}
		onchanged={list.load}
		ondeleted={userDeleted}
	/>
{/if}

{#if editing !== undefined}
	<RoleDialog
		bind:open={() => editing !== undefined, (open) => !open && (editing = undefined)}
		role={editing}
		users={users ?? []}
		onsaved={roleSaved}
		ondeleted={roleDeleted}
	/>
{/if}
