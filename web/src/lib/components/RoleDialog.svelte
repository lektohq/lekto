<script lang="ts">
	import Lock from '@lucide/svelte/icons/lock';
	import { untrack } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import Chip from '#lib/components/Chip.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import MultiPicker from '#lib/components/MultiPicker.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { quoted } from '#lib/i18n.ts';
	import { userLabel, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		KIND_LABEL,
		LEVEL_LABEL,
		LEVELS,
		OPERATION_LABEL,
		OPERATION_LINE,
		ROLE_NAME_MAX,
		levelOf,
		roleChanges,
		withLevel,
		withOperation,
		type Level,
		type Role
	} from '#lib/roles.ts';
	import { MANAGED_KINDS, OPERATIONS, type Operation, type Right } from '#lib/token-rights.ts';

	// A role: its name, how far it reaches into each kind of master data (nothing, creating,
	// maintaining), what it gives of the operation, and who has it. One save stores what was
	// changed, over the role as it is by then; deleting is in the footer. A user whose roles the
	// identity provider gives is a member by its group there: shown, not chosen.
	let {
		open = $bindable(false),
		role,
		users,
		onsaved,
		ondeleted
	}: {
		open?: boolean;
		/** The role to change; null for a new one. */
		role: Role | null;
		/** Every user, as `GET /users` gives them to admins. */
		users: readonly UserName[];
		onsaved: (saved: Role, created: boolean) => void;
		ondeleted: (id: string) => void;
	} = $props();

	let name = $state('');
	let rights = $state<Right[]>([]);
	let members = $state<string[]>([]);
	/** The role as the form started. */
	let started: Role | null = null;

	// The form starts when the dialog opens, and for another role.
	const roleId = $derived(role?.id ?? null);
	$effect(() => {
		void roleId;
		if (!open) return;
		untrack(() => {
			started = $state.snapshot(role);
			name = role?.name ?? '';
			rights = [...(role?.rights ?? [])];
			members = [...(role?.members ?? [])];
		});
	});

	const fromProvider = (user: UserName) => user.roles_from_provider === true;
	const living = $derived(users.filter((user) => !user.deleted_at));
	// The members the identity provider gives keep their place; the others are chosen here, among
	// the active users and those who have it already.
	const given = $derived(living.filter((user) => fromProvider(user) && members.includes(user.id)));
	const options = $derived(
		living
			.filter((user) => !fromProvider(user) && (user.active || members.includes(user.id)))
			.map((user) => ({ value: user.id, label: userLabel(user) }))
	);
	const chosen = $derived(members.filter((id) => options.some((option) => option.value === id)));
	const providerKnown = $derived(living.some(fromProvider));

	const gives = (operation: Operation) => rights.includes(operation);
	const give = (operation: Operation, on: boolean) =>
		(rights = withOperation(rights, operation, on));

	const choose = (picked: string[]) => (members = [...given.map((user) => user.id), ...picked]);

	async function save() {
		const form = { name: name.trim(), rights, members };
		if (started) onsaved(await change(started, form), false);
		else onsaved(await unwrap(api.POST('/api/v1/roles', { body: form })), true);
	}

	async function change(before: Role, form: Pick<Role, 'name' | 'rights' | 'members'>) {
		const params = { path: { id: before.id } };
		const now = await unwrap(api.GET('/api/v1/roles/{id}', { params }));
		const body = roleChanges(before, form, now);
		return unwrap(api.PATCH('/api/v1/roles/{id}', { params, body }));
	}

	async function remove() {
		if (!role) return;
		const { id } = role;
		await unwrap(api.DELETE('/api/v1/roles/{id}', { params: { path: { id } } }));
		open = false;
		ondeleted(id);
	}
</script>

<EditorShell
	bind:open
	title={role ? role.name : m.role_new()}
	shortTitle={m.user_role()}
	description={m.role_dialog_hint()}
	submitLabel={role ? m.save() : m.create()}
	disabled={name.trim() === ''}
	action={save}
	ondelete={role ? remove : undefined}
	deleteTitle={role ? m.role_delete_title({ name: role.name }) : ''}
	deleteDescription={m.role_delete_description()}
>
	<div class="flex flex-col gap-5">
		<Field.Field>
			<Field.Label for="role-name">{m.field_name()}</Field.Label>
			<Input id="role-name" bind:value={name} maxlength={ROLE_NAME_MAX} autocomplete="off" />
		</Field.Field>

		<!-- A row per kind: its name, and how far the role reaches, one of three (a bar,
		     web/DESIGN.md "Tabs and switches"). On a phone the bar goes below the name. -->
		<fieldset class="flex flex-col gap-3">
			<legend class="mb-3 text-sm font-medium">{m.nav_master_data()}</legend>
			{#each MANAGED_KINDS as { kind } (kind)}
				<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5">
					<span id="role-kind-{kind}" class="text-sm">{KIND_LABEL[kind]()}</span>
					<Segmented
						labelledby="role-kind-{kind}"
						size="sm"
						equal
						value={levelOf(rights, kind)}
						options={LEVELS.map((level) => ({ value: level, label: LEVEL_LABEL[level]() }))}
						onchange={(level) => (rights = withLevel(rights, kind, level as Level))}
					/>
				</div>
			{/each}
			<p class="text-xs text-muted-foreground">{m.role_levels_hint()}</p>
		</fieldset>

		<fieldset class="flex flex-col gap-3">
			<legend class="mb-3 text-sm font-medium">{m.role_operations()}</legend>
			{#each OPERATIONS as operation (operation)}
				<SwitchRow
					label={OPERATION_LABEL[operation]()}
					line={OPERATION_LINE[operation]()}
					bind:checked={() => gives(operation), (on) => give(operation, on)}
				/>
			{/each}
		</fieldset>

		<div class="flex flex-col gap-2">
			<span id="role-members" class="text-sm font-medium">{m.role_members()}</span>
			{#if given.length > 0}
				<div class="flex flex-wrap gap-1.5">
					{#each given as user (user.id)}
						<Chip variant="outline">{userLabel(user)}</Chip>
					{/each}
				</div>
			{/if}
			{#if options.length > 0}
				<MultiPicker label={m.role_members()} {options} selected={chosen} onchange={choose} />
			{/if}
			{#if providerKnown}
				<p class="text-xs text-muted-foreground">
					{m.role_members_provider({ group: quoted(name.trim() || '…') })}
				</p>
			{/if}
		</div>

		<Alert.Root>
			<Lock aria-hidden="true" />
			<Alert.Description>{m.role_admins_only()}</Alert.Description>
		</Alert.Root>
	</div>
</EditorShell>
