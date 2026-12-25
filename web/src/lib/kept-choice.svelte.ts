/**
 * A choice that takes effect at once and is kept on the server (web/DESIGN.md, "Saving and
 * leaving"): what a switch shows. It follows the press, and stands as the server has it once that
 * has answered. Of the answers to several presses the one to the newest counts, however late an
 * earlier one comes; a press the server did not keep counts for nothing.
 */
export class KeptChoice<T> {
	/** What the server has, as far as it has answered. */
	#confirmed = $state.raw() as T;
	/** What the last press asks for, until the server has answered it. */
	#wanted = $state.raw<{ choice: T } | null>(null);
	/** The presses so far, and which of them `#confirmed` answers. */
	#presses = 0;
	#answered = 0;
	readonly #save: (choice: T) => Promise<T>;

	/** `first` stands until something was read; `save` keeps a choice and answers what the server
	 * has then. */
	constructor(first: T, save: (choice: T) => Promise<T>) {
		this.#confirmed = first;
		this.#save = save;
	}

	get current(): T {
		return this.#wanted ? this.#wanted.choice : this.#confirmed;
	}

	/** Called before asking the server what it has; the answer goes to what it returns. One that
	 * may be older than a press, made before or meanwhile, counts for nothing. */
	reading(): (read: T) => void {
		const [before, waiting] = [this.#presses, this.#wanted !== null];
		return (read) => {
			if (!waiting && before === this.#presses) this.#confirmed = read;
		};
	}

	/** Take a press; throws what kept the server from keeping it. */
	async choose(choice: T): Promise<void> {
		const press = ++this.#presses;
		this.#wanted = { choice };
		try {
			const saved = await this.#save(choice);
			if (press > this.#answered) {
				this.#answered = press;
				this.#confirmed = saved;
			}
		} finally {
			if (press === this.#presses) this.#wanted = null;
		}
	}
}
