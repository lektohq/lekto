<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import Plus from '@lucide/svelte/icons/plus';
	import ShieldCheck from '@lucide/svelte/icons/shield-check';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import Chip from '#lib/components/Chip.svelte';
	import ProfileForm from '#lib/components/ProfileForm.svelte';
	import UserDeleteDialog from '#lib/components/UserDeleteDialog.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { latest } from '#lib/latest.ts';
	import { userLabel } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { recheckSession, session } from '#lib/session.svelte.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import EditorShell, { TALL } from '#lib/components/EditorShell.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import { loadProfile, type Profile, type ProfileData } from '#lib/profile.ts';
	import { home } from '#lib/navigation.ts';
	import { roleSummary, type Role as CustomRole } from '#lib/roles.ts';
	import { stillHere } from '#lib/still-here.ts';

	type Account = components['schemas']['AccountOut'];
	type Role = components['schemas']['Role'];

	// Everything an admin does with one account. Own account: no password reset, no removal of the
	// second factor or of the link to the identity provider; the settings have them. Deactivating
	// an account and giving up the own role Admin ask first. In parts as the settings have them:
	// the account, the profile, the identifiers at contacts; each keeps what was typed while
	// another shows. The frame is `EditorShell` without an action of its own (each part saves
	// itself): the body scrolls, title and parts stay, and on a phone it takes the whole screen
	// like every editor.
	let {
		open = $bindable(false),
		userId,
		roles,
		onchanged,
		ondeleted
	}: {
		open?: boolean;
		userId: string;
		/** The roles there are (`GET /roles`): their names, and what can be added. */
		roles: readonly CustomRole[];
		onchanged: () => void;
		/** The user is deleted, and the dialog closed. */
		ondeleted: (id: string) => void;
	} = $props();

	let account = $state<Account | null>(null);
	let problem = $state<string | null>(null);
	let busy = $state(false);
	let password = $state('');
	// What a part of the profile holds unsaved: the dialog asks before it closes over it.
	const unsaved = $state({ person: false, numbers: false });
	$effect(() => {
		if (open) {
			unsaved.person = false;
			unsaved.numbers = false;
		}
	});
	let revoke = $state(false);
	let resetError = $state<string | null>(null);
	let asked = $state<'totp' | 'oidc' | 'admin' | 'active'>('totp');
	let asking = $state(false);
	let deleting = $state(false);
	let profile = $state<ProfileData | null>(null);
	let profileProblem = $state<string | null>(null);
	let part = $state<'account' | 'profile' | 'identifiers'>('account');
	const parts = $derived([
		{ value: 'account', label: m.user_tab_account() },
		{ value: 'profile', label: m.profile_title(), hint: m.profile_hint() },
		{
			value: 'identifiers',
			label: m.profile_numbers(),
			count: profile ? profile.profile.numbers.length : undefined
		}
	]);

	// Whether it is the own account, as it was read: while the session ends (`leave`) nobody is
	// signed in any more, and what stands here goes on speaking to its owner.
	let own = $state(false);
	const here = stillHere(() => userId);

	const begin = latest();
	async function load(initial = false) {
		const current = begin();
		// After a change the dialog keeps showing the account until the new state arrives, and
		// with a problem above it where that one does not.
		if (initial) [account, problem] = [null, null];
		try {
			const data = await unwrap(
				api.GET('/api/v1/users/{id}', { params: { path: { id: userId } } })
			);
			if (!current()) return;
			if ('has_password' in data) {
				[account, problem] = [data, null];
				own = data.id === session.user?.id;
			} else problem = m.error_forbidden();
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	function profileSaved(changed: Profile) {
		if (profile) profile.profile = changed;
		onchanged();
	}

	async function loadProfileData() {
		profileProblem = null;
		try {
			profile = await loadProfile(userId);
		} catch (error) {
			profileProblem = describeError(error);
		}
	}

	$effect(() => {
		if (open) {
			password = '';
			revoke = false;
			resetError = null;
			part = 'account';
			profile = null;
			void load(true);
			void loadProfileData();
		}
	});

	async function run(action: () => Promise<unknown>, done: string) {
		busy = true;
		try {
			await action();
			toast.success(done);
			onchanged();
			await load();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	// The roles: Admin, built in (`role`), and the others (`roles`). Each change is saved at once.
	// The identity provider gives a linked user's roles while its groups do, and with an admin
	// group the role Admin too: shown, not changed (409 `roles_from_provider`).
	const admin = $derived(account?.role === 'admin');
	const provided = $derived(account?.roles_from_provider === true);
	const adminProvided = $derived(account?.admin_from_provider === true);
	const held = $derived(roles.filter((role) => account?.roles?.includes(role.id)));
	const free = $derived(provided ? [] : roles.filter((role) => !held.includes(role)));

	const change = (body: components['schemas']['UserPatch']) =>
		unwrap(api.PATCH('/api/v1/users/{id}', { params: { path: { id: userId } }, body }));

	const setRole = (role: Role) => run(() => change({ role }), m.user_saved());

	/** Give or take one role: the others stay as they are by now, not as this dialog read them. */
	const setRoles = (next: (held: string[]) => string[]) =>
		run(async () => {
			const params = { path: { id: userId } };
			const now = await unwrap(api.GET('/api/v1/users/{id}', { params }));
			await change({ roles: next(now.roles ?? []) });
		}, m.user_saved());

	const activate = () => run(() => change({ active: true }), m.user_saved());

	/** Ask before what no click here takes back whole. */
	function ask(question: typeof asked) {
		[asked, asking] = [question, true];
	}

	const question = $derived.by(() => {
		const name = account ? userLabel(account) : '';
		switch (asked) {
			case 'totp':
				return {
					title: m.user_totp_remove_of({ name }),
					description: m.user_totp_remove_confirm(),
					confirmLabel: m.user_totp_remove_do()
				};
			case 'oidc':
				return {
					title: m.user_oidc_remove_of({ name }),
					description: m.user_oidc_remove_confirm(),
					confirmLabel: m.user_oidc_remove_do()
				};
			case 'admin':
				return {
					title: m.user_own_admin(),
					description: m.user_own_admin_confirm(),
					detail: m.user_own_admin_back(),
					confirmLabel: m.user_own_admin_do()
				};
			case 'active':
				return {
					...(own
						? {
								title: m.user_own_deactivate(),
								description: m.user_own_deactivate_confirm(),
								detail: m.user_own_deactivate_back()
							}
						: {
								title: m.user_deactivate_named({ name }),
								description: m.user_deactivate_confirm({ name }),
								detail: m.user_deactivate_rules({ name })
							}),
					confirmLabel: m.user_deactivate()
				};
		}
	});

	async function resetPassword(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		resetError = null;
		try {
			await unwrap(
				api.POST('/api/v1/users/{id}/password', {
					params: { path: { id: userId } },
					body: { password, revoke_tokens: revoke }
				})
			);
			toast.success(m.user_password_reset_done());
			password = '';
		} catch (error) {
			resetError = describeError(error);
		} finally {
			busy = false;
		}
	}

	async function confirmed() {
		if (asked === 'admin') return leave({ role: 'user' });
		if (asked === 'active' && own) return leave({ active: false });
		if (asked === 'active') {
			const now = await change({ active: false });
			toast.success(m.user_saved());
			if (account) account = { ...account, ...now };
		} else if (asked === 'totp') {
			await unwrap(api.DELETE('/api/v1/users/{id}/totp', { params: { path: { id: userId } } }));
			toast.success(m.user_totp_removed());
			if (account) account.totp_enabled = false;
		} else {
			await unwrap(api.DELETE('/api/v1/users/{id}/oidc', { params: { path: { id: userId } } }));
			toast.success(m.user_oidc_removed());
			if (account) account.linked_accounts = [];
		}
		onchanged();
		void load();
	}

	/** Give up what the own account needs to be here: this page is the admins', and without the
	 * account the session is over (it leads to the sign-in page itself). */
	async function leave(given: components['schemas']['UserPatch']) {
		const still = here();
		const now = await change(given);
		if (account) account = { ...account, ...now };
		toast.success(now.active ? m.user_own_admin_done() : m.user_own_deactivate_done());
		await recheckSession();
		if (session.user && still()) await goto(home());
	}
</script>

<EditorShell
	bind:open
	bind:tab={() => part, (value) => (part = value as typeof part)}
	title={account ? userLabel(account) : m.loading()}
	shortTitle={m.user_tab_account()}
	tabs={account ? parts : undefined}
	class={TALL}
	dirty={unsaved.person || unsaved.numbers}
>
	{#if problem}
		<div class={[account && 'mb-5']}><LoadProblem {problem} onretry={() => load()} /></div>
	{/if}
	{#if account}
		<div class={['flex flex-col gap-5', part !== 'account' && 'hidden']}>
			<div class="flex flex-col gap-2">
				<span id="user-roles" class="text-sm font-medium">{m.user_roles()}</span>
				<div role="group" aria-labelledby="user-roles" class="flex flex-wrap items-center gap-1.5">
					{#if admin}
						<Chip
							removeLabel={m.user_role_remove({ name: m.role_admin() })}
							{busy}
							onremove={adminProvided
								? undefined
								: () => (own ? ask('admin') : void setRole('user'))}
						>
							{#snippet icon()}
								<ShieldCheck class="size-4 shrink-0" aria-hidden="true" />
							{/snippet}
							{m.role_admin()}
						</Chip>
					{/if}
					{#each held as role (role.id)}
						<Chip
							removeLabel={m.user_role_remove({ name: role.name })}
							{busy}
							onremove={provided
								? undefined
								: () => void setRoles((held) => held.filter((id) => id !== role.id))}
						>
							{role.name}
						</Chip>
					{/each}
					{#if provided}
						<Badge variant="muted">{m.user_roles_from_provider()}</Badge>
					{/if}
					{#if (!admin && !adminProvided) || free.length > 0}
						<DropdownMenu.Root>
							<DropdownMenu.Trigger disabled={busy}>
								{#snippet child({ props })}
									<Chip {...props} variant="add" disabled={false} {busy}>
										{#snippet icon()}<Plus class="size-4 shrink-0" aria-hidden="true" />{/snippet}
										{m.user_role()}
									</Chip>
								{/snippet}
							</DropdownMenu.Trigger>
							<DropdownMenu.Content align="start" class="w-72">
								{#if !admin && !adminProvided}
									<DropdownMenu.Item onSelect={() => void setRole('admin')}>
										<span class="flex flex-col gap-0.5">
											<span>{m.role_admin()}</span>
											<span class="text-xs text-muted-foreground">{m.role_admin_line()}</span>
										</span>
									</DropdownMenu.Item>
								{/if}
								{#each free as role (role.id)}
									<DropdownMenu.Item
										onSelect={() => void setRoles((held) => [...new Set([...held, role.id])])}
									>
										<span class="flex flex-col gap-0.5">
											<span>{role.name}</span>
											<span class="text-xs text-muted-foreground">{roleSummary(role.rights)}</span>
										</span>
									</DropdownMenu.Item>
								{/each}
							</DropdownMenu.Content>
						</DropdownMenu.Root>
					{/if}
				</div>
				<p class="text-xs text-muted-foreground">
					{#if admin}
						{m.user_roles_admin_hint()}
					{:else if held.length === 0}
						{m.user_roles_none_hint()}
					{:else}
						{m.user_roles_always()}
					{/if}
					{#if provided}{m.user_roles_provider_hint()}{/if}
				</p>
			</div>
			<div class="flex items-center justify-between gap-3">
				<span>{account.active ? m.user_active() : m.user_inactive()}</span>
				<Button
					variant="outline"
					{busy}
					onclick={() => (account!.active ? ask('active') : void activate())}
				>
					{account.active ? m.user_deactivate() : m.user_activate()}
				</Button>
			</div>
			{#if !own}
				<form class="flex flex-col gap-3 border-t pt-4" onsubmit={resetPassword} novalidate>
					<Field.Field>
						<Field.Label for="user-password">{m.user_password_reset()}</Field.Label>
						<Input
							id="user-password"
							type="password"
							autocomplete="new-password"
							bind:value={password}
							aria-invalid={resetError ? true : undefined}
							aria-describedby={resetError ? 'user-password-error' : undefined}
						/>
						{#if resetError}<Field.Error id="user-password-error">{resetError}</Field.Error>{:else}
							<Field.Description>{m.password_rules()}</Field.Description>
						{/if}
					</Field.Field>
					<div class="flex flex-col gap-1.5">
						<Choice bind:checked={revoke} aria-describedby="user-revoke-hint">
							{m.password_revoke_tokens()}
						</Choice>
						<p id="user-revoke-hint" class="pl-6 text-sm text-muted-foreground">
							{m.password_revoke_tokens_hint()}
						</p>
					</div>
					<div>
						<Button type="submit" {busy} disabled={password === ''}>
							{m.user_password_reset()}
						</Button>
					</div>
				</form>
			{/if}
			<div class="flex flex-col gap-2 border-t pt-4">
				<p class="text-sm text-muted-foreground">
					{account.totp_enabled ? m.user_totp_on() : m.user_totp_off()}
					·
					{account.linked_accounts.length > 0 ? m.user_oidc_on() : m.user_oidc_off()}
				</p>
				<div class="flex flex-wrap gap-2">
					{#if account.totp_enabled && !own}
						<Button variant="outline" {busy} onclick={() => ask('totp')}>
							{m.user_totp_remove()}
						</Button>
					{/if}
					{#if account.linked_accounts.length > 0 && !own}
						<Button variant="outline" {busy} onclick={() => ask('oidc')}>
							{m.user_oidc_remove()}
						</Button>
					{/if}
					{#if !own}
						<Button variant="destructive" {busy} onclick={() => (deleting = true)}>
							{m.user_delete()}
						</Button>
					{/if}
				</div>
			</div>
		</div>
		{#if profileProblem && part !== 'account'}
			<LoadProblem problem={profileProblem} onretry={loadProfileData} />
		{/if}
		{#if profile}
			<div class={[part !== 'profile' && 'hidden']}>
				<ProfileForm
					data={profile}
					userId={account.id}
					part="person"
					onsaved={profileSaved}
					ondirty={(dirty) => (unsaved.person = dirty)}
				/>
			</div>
			<div class={[part !== 'identifiers' && 'hidden']}>
				<ProfileForm
					data={profile}
					userId={account.id}
					part="numbers"
					onsaved={profileSaved}
					ondirty={(dirty) => (unsaved.numbers = dirty)}
				/>
			</div>
		{:else if part !== 'account' && !profileProblem}
			<Loading class="text-sm" />
		{/if}
	{:else if !problem}
		<Loading class="text-sm" />
	{/if}
</EditorShell>

<ConfirmDialog bind:open={asking} {...question} onconfirm={confirmed} />

{#if account}
	<UserDeleteDialog
		bind:open={deleting}
		{userId}
		username={userLabel(account)}
		ondeleted={() => {
			const id = userId; // gone from the page's state with the dialog
			open = false;
			ondeleted(id);
		}}
	/>
{/if}
