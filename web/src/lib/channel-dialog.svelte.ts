/**
 * What the dialog of a mailbox and the dialog of an intake folder share: the form, started when
 * the dialog opens and for another channel (the same channel as a new object keeps what is being
 * typed), the test of its connection or the check of its paths (an answer to an earlier one, or
 * to one the form has left behind, is dropped), a run on demand, saving a new or a changed one,
 * and deleting it from the footer. Create it while the dialog is set up, like `$effect`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-system.md`.
 */
import { untrack } from 'svelte';
import { toast } from 'svelte-sonner';
import { describeError, reportError } from '#lib/errors.ts';
import { latest } from '#lib/latest.ts';

/** What differs between the two dialogs: the calls, the form, the words, what follows a test. */
export interface ChannelDialogSettings<Channel extends { id: string }, Form, Found> {
	/** The channel to change; null for a new one. */
	channel: () => Channel | null;
	open: () => boolean;
	/** Closes the dialog. */
	close: () => void;
	formOf: (channel: Channel | null) => Form;
	/** What starts with the form besides it: the first part, the choices to load. */
	onstart: () => void;
	create: (form: Form) => Promise<unknown>;
	patch: (id: string, form: Form) => Promise<Channel>;
	remove: (id: string) => Promise<unknown>;
	/** The next run at once ("Jetzt abrufen", "Jetzt einlesen"). */
	run: (id: string) => Promise<unknown>;
	/** The toast once the run is asked for. */
	queued: () => string;
	/** The test of the connection or the check of the paths, as the form and the stored channel
	 * ask it. */
	test: (form: Form, id: string | null) => Promise<Found>;
	/** What an answer the form still asks for brings besides itself. */
	tested?: (found: Found) => void;
	/** After saving: the changed one as the API answered, null for a new one. */
	onsaved: (changed: Channel | null) => void;
	/** After deleting it from the footer: the one the dialog showed is gone. */
	ondeleted: (id: string) => void;
}

export class ChannelDialog<Channel extends { id: string }, Form, Found> {
	form: Form;
	/** What the latest test found, while the form still asks it. */
	found = $state<Found | null>(null);
	testing = $state(false);
	problem = $state<string | null>(null);
	running = $state(false);
	readonly #settings: ChannelDialogSettings<Channel, Form, Found>;
	readonly #begin = latest();
	/** The id of the stored channel; null for a new one. */
	readonly id: string | null;

	constructor(settings: ChannelDialogSettings<Channel, Form, Found>) {
		this.#settings = settings;
		this.form = $state(settings.formOf(null));
		this.id = $derived(settings.channel()?.id ?? null);

		$effect(() => {
			void this.id;
			if (!settings.open()) return;
			untrack(() => {
				this.form = settings.formOf(settings.channel());
				this.forgetTest();
				settings.onstart();
			});
		});
	}

	/** What a test found says nothing of another connection or other paths: forget it when the
	 * form changes what it asks with. */
	forgetTest = (): void => {
		this.#begin();
		this.testing = false;
		this.found = null;
		this.problem = null;
	};

	test = async (): Promise<void> => {
		this.forgetTest();
		const current = this.#begin();
		this.testing = true;
		try {
			const found = await this.#settings.test(this.form, this.id);
			if (!current()) return;
			this.found = found;
			this.#settings.tested?.(found);
		} catch (error) {
			if (current()) this.problem = describeError(error);
		} finally {
			if (current()) this.testing = false;
		}
	};

	/** The next run at once (a stored channel that is not paused). */
	runNow = async (): Promise<void> => {
		const channel = this.#settings.channel();
		if (!channel) return;
		this.running = true;
		try {
			await this.#settings.run(channel.id);
			toast.success(this.#settings.queued());
		} catch (error) {
			reportError(error);
		} finally {
			this.running = false;
		}
	};

	save = async (): Promise<void> => {
		const { channel, create, patch, onsaved } = this.#settings;
		const stored = channel();
		if (stored) {
			onsaved(await patch(stored.id, this.form));
		} else {
			await create(this.form);
			onsaved(null);
		}
	};

	/** Save a stored channel whose dialog stays open: the form starts anew with what the API
	 * answered, unless something was typed meanwhile. Whether it did. */
	saveOpen = async (): Promise<boolean> => {
		const { channel, formOf, patch, onsaved } = this.#settings;
		const stored = channel();
		if (!stored) return false;
		const sent = JSON.stringify(this.form);
		const changed = await patch(stored.id, this.form);
		onsaved(changed);
		if (JSON.stringify(this.form) !== sent) return false;
		this.form = formOf(changed);
		return true;
	};

	remove = async (): Promise<void> => {
		const channel = this.#settings.channel();
		if (!channel) return;
		await this.#settings.remove(channel.id);
		this.#settings.close();
		this.#settings.ondeleted(channel.id);
	};
}
