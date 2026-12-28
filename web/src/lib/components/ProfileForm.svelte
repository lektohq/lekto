<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import ChipInput from '#lib/components/ChipInput.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import IdentifiersEditor from '#lib/components/IdentifiersEditor.svelte';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError, FormIncomplete } from '#lib/errors.ts';
	import {
		type IdentifierRow,
		namingKinds,
		numbersOf,
		personKinds,
		rowsOf
	} from '#lib/identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { type Profile, type ProfileData, PROFILE_LIMITS } from '#lib/profile.ts';
	import DateInput from '#lib/components/DateInput.svelte';

	// A user's profile: the display name others see, and what only the user
	// and admins see: other names, birth date, e-mail and the person's own identifiers. Found in
	// a document, they tell whose it is; none of it goes to the language model. With them the
	// user's identifiers at contacts: private too, entered, taken over or declined
	// here. `userId` null: the caller's own (settings); else an admin edits another user's (user
	// management). `part`: the person, their identifiers at contacts, or both; each saves only
	// its own (the settings show them in two tabs). Changes not saved are
	// guarded.
	let {
		data,
		userId = null,
		part = 'all',
		onsaved,
		ondirty
	}: {
		data: ProfileData;
		userId?: string | null;
		part?: 'person' | 'numbers' | 'all';
		onsaved?: (profile: Profile) => void;
		/** Whether the form holds something unsaved, whenever that changes: a dialog around it
		 * asks before it closes. */
		ondirty?: (dirty: boolean) => void;
	} = $props();

	const uid = $props.id();
	const person = $derived(part !== 'numbers');
	const atContacts = $derived(part !== 'person');

	/** What the fields hold. */
	interface Held {
		displayName: string;
		aliases: string[];
		birthDate: string;
		email: string;
		identifiers: IdentifierRow[];
		numbers: IdentifierRow[];
	}

	const heldOf = (profile: Profile): Held => ({
		displayName: profile.display_name ?? '',
		aliases: [...profile.aliases],
		birthDate: profile.birth_date ?? '',
		email: profile.email ?? '',
		identifiers: rowsOf(profile.identifiers),
		numbers: rowsOf(profile.numbers)
	});

	let form = $state(untrack(() => heldOf(data.profile)));
	let opened = $state<number | null>(null);
	let openedNumber = $state<number | null>(null);
	/** The date of birth is typed in part: there is nothing to send yet. */
	let partialBirth = $state(false);
	let saved = $state(untrack(() => JSON.stringify(bodyOf(form))));
	/** What is on its way to be saved. */
	let sending = $state<string | null>(null);
	let problem = $state<string | null>(null);
	const busy = $derived(sending !== null);

	function topicsOf(contact: string): readonly string[] {
		return data.contacts.find((item) => item.id === contact)?.topic_ids ?? [];
	}

	/** What the form sends of what the fields hold: its own part only. */
	function bodyOf({ displayName, aliases, birthDate, email, identifiers, numbers }: Held) {
		return {
			...(person
				? {
						display_name: displayName.trim() || null,
						aliases,
						birth_date: birthDate || null,
						email: email.trim() || null,
						identifiers: identifiers
							.filter((item) => item.value.trim() !== '')
							.map((item) => ({ kind: item.kind, value: item.value.trim() }))
					}
				: {}),
			...(atContacts ? numbersOf(numbers, topicsOf) : {})
		};
	}

	// While it saves, what was typed since.
	const dirty = $derived(partialBirth || JSON.stringify(bodyOf(form)) !== (sending ?? saved));
	$effect(() => ondirty?.(dirty));

	/** Show the saved profile; a field typed into since it was `sent` keeps that. */
	function follow(sent: Held, profile: Profile) {
		const fresh = heldOf(profile);
		const typed = Object.entries($state.snapshot(form)).filter(
			([key, value]) => JSON.stringify(value) !== JSON.stringify(sent[key as keyof Held])
		);
		saved = JSON.stringify(bodyOf(fresh));
		form = { ...fresh, ...Object.fromEntries(typed) };
	}

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
		if (partialBirth) {
			problem = describeError(new FormIncomplete());
			return;
		}
		const sent = $state.snapshot(form);
		const body = bodyOf(sent);
		sending = JSON.stringify(body);
		problem = null;
		try {
			const changed = await unwrap(
				userId === null
					? api.PATCH('/api/v1/auth/me/profile', { body })
					: api.PATCH('/api/v1/users/{id}/profile', {
							params: { path: { id: userId } },
							body
						})
			);
			follow(sent, changed);
			toast.success(part === 'numbers' ? m.numbers_saved() : m.profile_saved());
			onsaved?.(changed);
		} catch (error) {
			problem = describeError(error);
		} finally {
			sending = null;
		}
	}
</script>

<!-- The API checks the address and says so in the language of the UI. -->
<form class="flex flex-col gap-4" novalidate onsubmit={save}>
	{#if person}
		<Field.Field>
			<HintLabel
				for="{uid}-name"
				label={m.profile_display_name()}
				hint={m.profile_display_name_hint()}
				hintId="{uid}-name-hint"
			/>
			<Input
				id="{uid}-name"
				bind:value={form.displayName}
				maxlength={PROFILE_LIMITS.displayName}
				autocomplete={userId ? 'off' : 'name'}
				aria-describedby="{uid}-name-hint"
			/>
		</Field.Field>
		<Field.Field>
			<HintLabel
				id="{uid}-aliases-label"
				label={m.profile_aliases()}
				hint={m.profile_aliases_hint()}
				hintId="{uid}-aliases-hint"
			/>
			<ChipInput
				bind:values={form.aliases}
				labelledby="{uid}-aliases-label"
				describedby="{uid}-aliases-hint"
				addLabel={m.profile_alias_chip()}
				inputLabel={m.profile_alias_input()}
				maxlength={PROFILE_LIMITS.alias}
				max={PROFILE_LIMITS.aliases}
			/>
		</Field.Field>
		<div class="grid gap-4 sm:grid-cols-2">
			<Field.Field>
				<Field.Label for="{uid}-birth">{m.profile_birth_date()}</Field.Label>
				<DateInput
					id="{uid}-birth"
					label={m.profile_birth_date()}
					bind:value={form.birthDate}
					onunreadable={(is) => (partialBirth = is)}
				/>
			</Field.Field>
			<Field.Field>
				<Field.Label for="{uid}-email">{m.profile_email()}</Field.Label>
				<Input
					id="{uid}-email"
					type="email"
					bind:value={form.email}
					autocomplete={userId ? 'off' : 'email'}
				/>
			</Field.Field>
		</div>
		<Field.Field>
			<Field.Label id="{uid}-identifiers-label">{m.profile_identifiers()}</Field.Label>
			<IdentifiersEditor
				labelledby="{uid}-identifiers-label"
				bind:rows={form.identifiers}
				bind:opened
				kinds={personKinds()}
				hint={m.profile_identifiers_hint()}
			/>
		</Field.Field>
	{/if}
	{#if atContacts}
		<!-- In the settings their tab names them. -->
		<Field.Field>
			{#if part === 'all'}
				<Field.Label id="{uid}-numbers-label">{m.profile_numbers()}</Field.Label>
			{/if}
			<IdentifiersEditor
				labelledby={part === 'all' ? `${uid}-numbers-label` : undefined}
				bind:rows={form.numbers}
				bind:opened={openedNumber}
				kinds={namingKinds()}
				topics={data.topics}
				contacts={data.contacts}
				hint={m.profile_numbers_hint()}
			/>
		</Field.Field>
	{/if}
	{#if problem}
		<p class="text-sm text-destructive" role="alert">{problem}</p>
	{/if}
	<div>
		<Button type="submit" {busy}>{m.save()}</Button>
	</div>
</form>
<UnsavedGuard {dirty} />
