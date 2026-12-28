// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.

import type { PDFDocumentProxy, PDFWorker } from 'pdfjs-dist/legacy/build/pdf.mjs';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
import { loadPart } from '#lib/app-part.ts';
import { BASE } from '#lib/base.ts';

/** A PDF that is open, or on its way there. */
export interface OpenPdf {
	document: Promise<PDFDocumentProxy>;
	close: () => void;
}

/** The worker that waits for the next file. Each serves one file at a time and waits again only
 * once it gave that file back: one that hangs or died gets no other. */
let idle: PDFWorker | null = null;

/** Keep a worker for the next file; one is enough, and one that never started is none. */
function keep(worker: PDFWorker) {
	if (idle || !worker.port) worker.destroy();
	else idle = worker;
}

/** The worker's file, for the browser's cache: PDF.js itself asks for it once, and never again
 * after it did not arrive. */
async function readWorker() {
	const answer = await fetch(new Request(new URL(workerUrl, location.origin)));
	if (!answer.ok) throw new TypeError(`Failed to fetch the worker (${answer.status})`);
	await answer.arrayBuffer();
}

/** PDF.js on demand (about half a megabyte), its worker and data files from this site: what
 * opens a file with it. */
export async function pdfReader(): Promise<(data: Uint8Array) => OpenPdf> {
	const [pdfjs] = await loadPart(() =>
		Promise.all([import('pdfjs-dist/legacy/build/pdf.mjs'), idle ? null : readWorker()])
	);
	pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
	return (data) => {
		const worker = idle ?? new pdfjs.PDFWorker();
		idle = null;
		const task = pdfjs.getDocument({
			data,
			worker,
			wasmUrl: `${BASE}/pdfjs/wasm/`,
			standardFontDataUrl: `${BASE}/pdfjs/standard_fonts/`,
			cMapUrl: `${BASE}/pdfjs/cmaps/`,
			cMapPacked: true,
			iccUrl: `${BASE}/pdfjs/iccs/`
		});
		return {
			document: task.promise,
			close: () =>
				void task.destroy().then(
					() => keep(worker),
					() => worker.destroy()
				)
		};
	};
}
