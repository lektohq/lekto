<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import ProfileForm from '#lib/components/ProfileForm.svelte';
	import Select from '#lib/components/Select.svelte';
	import UserDeleteDialog from '#lib/components/UserDeleteDialog.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { userLabel } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import EditorShell, { TALL } from '#lib/components/EditorShell.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import { loadProfile, type Profile, type ProfileData } from '#lib/profile.ts';

	type Account = components['schemas']['AccountOut'];
	type Role = components['schemas']['Role'];

	// Everything an admin does with one account. Own account: no password reset, no removal of the
	// second factor; the settings have them. In parts as the
	// settings have them: the account, the profile, the identifiers at
	// contacts; each keeps what was typed while another shows. The frame is `EditorShell` without
	// an action of its own (each part saves itself): the body scrolls, title and parts stay, and on
	// a phone it takes the whole screen like every editor.
	let {
		open = $bindable(false),
		userId,
		onchanged
	}: { open?: boolean; userId: string; onchanged: () => void } = $props();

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
	let confirm = $state<'totp' | 'oidc' | null>(null);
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

	const own = $derived(account?.id === session.user?.id);

	async function load(initial = false) {
		// After a change the dialog keeps showing the account until the new state arrives.
		if (initial) account = null;
		problem = null;
		try {
			const data = await unwrap(
				api.GET('/api/v1/users/{id}', { params: { path: { id: userId } } })
			);
			if ('has_password' in data) account = data;
			else problem = m.error_forbidden();
		} catch (error) {
			problem = describeError(error);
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

	// The role as chosen while it is being saved; refused, the field shows the stored one again.
	let roleChoice = $state<string | null>(null);
	const setRole = (role: string) => {
		roleChoice = role;
		return run(
			() =>
				unwrap(
					api.PATCH('/api/v1/users/{id}', {
						params: { path: { id: userId } },
						body: { role: role as Role }
					})
				),
			m.user_saved()
		).finally(() => (roleChoice = null));
	};

	const setActive = (active: boolean) =>
		run(
			() =>
				unwrap(
					api.PATCH('/api/v1/users/{id}', { params: { path: { id: userId } }, body: { active } })
				),
			m.user_saved()
		);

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
		if (confirm === 'totp') {
			await unwrap(api.DELETE('/api/v1/users/{id}/totp', { params: { path: { id: userId } } }));
			toast.success(m.user_totp_removed());
		} else if (confirm === 'oidc') {
			await unwrap(api.DELETE('/api/v1/users/{id}/oidc', { params: { path: { id: userId } } }));
			toast.success(m.user_oidc_removed());
		}
		onchanged();
		await load();
	}
</script>

<EditorShell
	bind:open
	bind:tab={() => part, (value) => (part = value as typeof part)}
	title={account ? userLabel(account) : m.loading()}
	shortTitle={m.user_tab_account()}
	tabs={account && !problem ? parts : undefined}
	class={TALL}
	dirty={unsaved.person || unsaved.numbers}
>
	{#if problem}
		<LoadProblem {problem} onretry={() => load()} />
	{:else if account}
		<div class={['flex flex-col gap-5', part !== 'account' && 'hidden']}>
			<Field.Field>
				<Field.Label for="user-role">{m.user_role()}</Field.Label>
				<Select
					id="user-role"
					bind:value={() => roleChoice ?? account?.role ?? 'user', (next) => void setRole(next)}
					disabled={busy}
					options={[
						{ value: 'user', label: m.role_user() },
						{ value: 'admin', label: m.role_admin() }
					]}
				/>
			</Field.Field>
			<div class="flex items-center justify-between gap-3">
				<span>{account.active ? m.user_active() : m.user_inactive()}</span>
				<Button variant="outline" {busy} onclick={() => setActive(!account!.active)}>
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
					<Choice bind:checked={revoke}>{m.user_revoke_tokens()}</Choice>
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
						<Button variant="outline" {busy} onclick={() => (confirm = 'totp')}>
							{m.user_totp_remove()}
						</Button>
					{/if}
					{#if account.linked_accounts.length > 0}
						<Button variant="outline" {busy} onclick={() => (confirm = 'oidc')}>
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
		{#if profileProblem}
			{#if part !== 'account'}
				<LoadProblem problem={profileProblem} onretry={loadProfileData} />
			{/if}
		{:else if profile}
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
		{:else if part !== 'account'}
			<Loading class="text-sm" />
		{/if}
	{:else}
		<Loading class="text-sm" />
	{/if}
</EditorShell>

<ConfirmDialog
	bind:open={() => confirm !== null, (value) => !value && (confirm = null)}
	title={confirm === 'totp'
		? m.user_totp_remove_of({ name: account ? userLabel(account) : '' })
		: m.user_oidc_remove_of({ name: account ? userLabel(account) : '' })}
	description={confirm === 'totp' ? m.user_totp_remove_confirm() : m.user_oidc_remove_confirm()}
	confirmLabel={confirm === 'totp' ? m.user_totp_remove_do() : m.user_oidc_remove_do()}
	onconfirm={confirmed}
/>

{#if account}
	<UserDeleteDialog
		bind:open={deleting}
		{userId}
		username={userLabel(account)}
		ondeleted={() => {
			open = false;
			onchanged();
		}}
	/>
{/if}
