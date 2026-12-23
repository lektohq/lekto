<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { tick } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import Select from '#lib/components/Select.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { reportError } from '#lib/errors.ts';
	import {
		spaceLabel,
		userChoice,
		userLabel,
		userName,
		type Space,
		type UserName
	} from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';

	type Role = components['schemas']['SpaceRole'];

	// Who is in a space: readers see its green documents, editors every document and the space's
	// rules, members and name. The user of a personal space always edits it, and a space keeps one
	// editor; the API refuses the rest (422).
	let {
		open = $bindable(false),
		space,
		users,
		onchanged
	}: {
		open?: boolean;
		space: Space;
		users: readonly UserName[];
		/** The members of the space `id` changed: the space as the API answers it, or none once
		 * the caller took themselves out and no longer sees it. */
		onchanged: (id: string, now?: Space) => void;
	} = $props();

	let userId = $state('');
	let role = $state<Role>('read');
	let busy = $state(false);
	let title = $state<HTMLElement | null>(null);

	const label = $derived(spaceLabel(space, users, session.user?.id));
	// Members come with their names; others are named by the users list.
	const name = (id: string) => {
		const member = space.members.find((entry) => entry.user_id === id);
		return member ? userLabel(member) : userName(users, id);
	};
	const editors = $derived(space.members.filter((member) => member.role === 'edit').length);
	// The user of a personal space stays an editor; the last editor of a space stays one.
	const fixed = (member: Space['members'][number]) =>
		member.user_id === space.personal_of || (member.role === 'edit' && editors === 1);
	const candidates = $derived(
		users.filter(
			(user) => user.active !== false && !space.members.some((member) => member.user_id === user.id)
		)
	);
	const roles = $derived([
		{ value: 'read', label: m.space_role_read() },
		{ value: 'edit', label: m.space_role_edit() }
	]);

	// A member's role as chosen while it is being saved; refused (the last editor, no
	// connection), the field shows the stored one again. Taken, it gives way to the space
	// read anew.
	let choice = $state<{ id: string; role: Role } | null>(null);
	$effect(() => {
		void space.members;
		choice = null;
	});

	async function set(id: string, next: Role) {
		busy = true;
		choice = { id, role: next };
		try {
			const changed = await unwrap(
				api.PUT('/api/v1/spaces/{id}/members/{user_id}', {
					params: { path: { id: space.id, user_id: id } },
					body: { role: next }
				})
			);
			toast.success(m.members_saved());
			onchanged(space.id, changed);
			userId = '';
		} catch (error) {
			choice = null;
			reportError(error);
		} finally {
			busy = false;
		}
	}

	// Removing a member asks first (web/DESIGN.md, "Destructive actions").
	let removing = $state<(typeof space.members)[number] | null>(null);

	// Run by the question (`ConfirmDialog`): refused, it stays with the reason as a toast.
	async function remove(id: string) {
		busy = true;
		try {
			const changed = await unwrap(
				api.DELETE('/api/v1/spaces/{id}/members/{user_id}', {
					params: { path: { id: space.id, user_id: id } }
				})
			);
			toast.success(m.members_removed());
			onchanged(space.id, changed);
			if (!changed) return;
			await tick();
			focusAfterDelete(document.getElementById('member-user'), title);
		} finally {
			busy = false;
		}
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content size="md">
		<Dialog.Header>
			<Dialog.Title bind:ref={title}>{m.members_title({ name: label })}</Dialog.Title>
			<Dialog.Description>
				{#if space.personal_of !== null}
					{m.members_personal_hint({ name: name(space.personal_of) })}
				{/if}
				{m.members_hint()}
			</Dialog.Description>
		</Dialog.Header>

		<ul class="flex flex-col gap-2">
			{#each space.members as member (member.user_id)}
				<li class="flex items-center gap-2">
					<span class="min-w-0 flex-1 truncate">{userLabel(member)}</span>
					{#if fixed(member)}
						<Badge variant="note">{m.space_role_edit()}</Badge>
					{:else if !member.active}
						<!-- A deactivated member takes no new role; an editor removes them. -->
						<Badge variant="muted">{m.user_inactive()}</Badge>
						<IconButton
							disabled={busy}
							label={m.members_remove({ name: userLabel(member) })}
							onclick={() => (removing = member)}
						>
							<X aria-hidden="true" />
						</IconButton>
					{:else}
						<Select
							aria-label={m.members_role_of({ name: name(member.user_id) })}
							bind:value={
								() => (choice?.id === member.user_id ? choice.role : member.role),
								(next) => void set(member.user_id, next as Role)
							}
							options={roles}
							disabled={busy}
							class="w-40"
						/>
						<IconButton
							disabled={busy}
							label={m.members_remove({ name: name(member.user_id) })}
							onclick={() => (removing = member)}
						>
							<X aria-hidden="true" />
						</IconButton>
					{/if}
				</li>
			{/each}
		</ul>

		{#if candidates.length > 0}
			<div class="flex flex-col gap-3 border-t pt-4">
				<Field.Field>
					<Field.Label for="member-user">{m.members_add()}</Field.Label>
					<Select
						id="member-user"
						bind:value={userId}
						options={[
							{ value: '', label: m.members_choose_user() },
							...candidates.map((user) => ({ value: user.id, label: userChoice(user) }))
						]}
					/>
				</Field.Field>
				<Field.Field>
					<Field.Label for="member-role">{m.members_role()}</Field.Label>
					<Select
						id="member-role"
						value={role}
						options={roles}
						onchange={(value) => (role = value as Role)}
					/>
				</Field.Field>
				<div>
					<Button {busy} disabled={!userId} onclick={() => set(userId, role)}>
						{m.members_grant()}
					</Button>
				</div>
			</div>
		{/if}
	</Dialog.Content>
</Dialog.Root>

<ConfirmDialog
	bind:open={() => removing !== null, (next) => !next && (removing = null)}
	title={m.members_remove({ name: removing ? userLabel(removing) : '' })}
	description={m.members_remove_confirm()}
	confirmLabel={m.members_remove_do()}
	onconfirm={async () => {
		if (removing) await remove(removing.user_id);
	}}
/>
